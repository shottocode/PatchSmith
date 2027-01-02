"""Workflow on a game profile: translate, apply, restore, status.

Safety of the game's files:
- before the first change the original is copied next to it as <file>.patchsmith-originale
  (copy to a temporary file, fingerprint check, then rename: never a half-finished backup);
- next to the backup there is <file>.patchsmith-info with the fingerprint of the original, the fingerprints of
  everything we wrote and the files created. It lives in the game's folder, so it holds for
  any game profile and even if the tool is moved;
- the fingerprint of what we are about to write is recorded BEFORE writing;
- if the game's file is changed by someone else (an update), it becomes the new original and the
  old original is kept with a version number;
- the texts are always extracted from the original.
"""
import collections
import datetime
import glob
import hashlib
import json
import math
import os
import re
import shutil
import stat
import struct
import unicodedata

from . import (__version__, adapter_csv, adapter_gamemaker, adapter_ink, adapter_lines, adapter_renpy, adapter_rpgmaker,
               adapter_tyrano, adapter_unity_assets, adapter_unity_loc, adapter_webjson, archive)
from . import (adapter_webui, adapter_xna, shared_file, font_unity, gamemaker_code, gamemaker_native, gettext_files,
               familiar, glossary, interruption, language, legacy, main_character, menu_words, names as game_names,
               people, progress, plurals, rpgmaker_terms, same_names, series, single_words, speakers, trial,
               typed_words, vulgar, web_texts)
from .characters import (ASCII, Filter, adapt_chars, adapt_without, lacks_letters, newly_replaced, typical_letters,
                         undrawable, without_substitutes)
from .ai_service import Declined
from .backend import TURN_HY, BackendError, NotInstalled, _weight, _unchanged, translation_problems, clean
from .system import game_open
from .text import _TOKEN, split_lines, is_readable_text, protect, reassemble_lines, restore_placeholders
from .text import DETAIL, words_only

# The program: code, downloaded components (components/), rules (data/), smith.py. It always stays here.
PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The user's data (USER_DATA): normally next to the program (None = PROJECT_FOLDER, read when needed).
# The environment variable PATCHSMITH_DATA (PATCHSMITH_DATI in earlier versions) moves them to another folder: the
# automatic tests use it so they never touch the real data. The translator for XUnity is started by the game, which
# normally does not have the variable: it uses the data next to the program.
_DATA_VARIABLE = os.environ.get("PATCHSMITH_DATA") or os.environ.get("PATCHSMITH_DATI")
DATA_ROOT = os.path.abspath(_DATA_VARIABLE) if _DATA_VARIABLE else None
USER_DATA = ("profiles", "memory", "logs", "languages", "configurations", "save-backups", "settings.json",
               "services.json")
# the Italian names from before 0.1.0: migrate_data moves them to the English ones; until it succeeds (a folder in
# use) data_folder and components_folder still find the old ones
ITALIAN_NAMES = {"profiles": "profili", "memory": "memoria", "logs": "registri", "languages": "lingue",
                 "configurations": "configurazioni", "save-backups": "salvataggi", "settings.json": "impostazioni.json",
                 "services.json": "stato_servizi.json", "components": "componenti"}
USER_DATA_BEFORE = tuple(ITALIAN_NAMES[n] for n in USER_DATA)
BACKUP_SUFFIX = adapter_webui.BACKUP_SUFFIX  # ".patchsmith-originale"
# without a final ".json": Forager (and other GameMaker games) load every local/*.json as a language, ours too
INFO_SUFFIX = ".patchsmith-info"
NO_CONSENT = 'to change the game\'s program I need your consent: press "Analyze and translate".'
OLD_INFO_SUFFIX = ".patchsmith-info.json"  # up to 0.12: still read, and renamed on the first write
INFO_SUFFIXES = (INFO_SUFFIX, OLD_INFO_SUFFIX)
TEXTS_PER_GROUP = 150  # the translation memory is saved after each group
MAX_FINGERPRINTS = 50
# translator passes for the same text (2 or 3 for each "Analyze and translate"): beyond that, a saved translation
# that is suspect or unfit for the game stays as it is (it is not re-translated at every run)
MAX_ATTEMPTS = 6
FAST_SUFFIX = ".fast.json"  # next to the translation memory: see Project.fast_texts
FOUND = ("Characters recognized from the game's texts: women %s; men %s. You can change them in \"Glossary\", tab "
         "\"Characters\".")
MAX_FOUND = 12  # names of each kind in that line
OTHER_NAME = "it says a name differently from your correction"  # why a translation is redone: see Glossary.names
# a game translated only in part by someone else
IN_PART = "Part of the game is already in %s: I only translate the %d texts that are still in %s."
PREVIOUS_SUFFIX = ".previous.json"  # the translations replaced in "Fix translations": see corrections.previous


def data_folder(*parts):
    """Path among the user's data (profiles, memory, settings.json...): see DATA_ROOT. A folder with the old Italian
    name not yet moved (migrate_data) is used as long as the new one does not exist."""
    return trial.path_of(parts) or _with_fallback(DATA_ROOT or PROJECT_FOLDER, parts)


def components_folder(*parts):
    """The downloaded components (Ollama and the models, BepInEx, XUnity) and the plugin sources: components/ next to
    the program (or componenti/, the old name, until it has been moved)."""
    return _with_fallback(PROJECT_FOLDER, ("components",) + parts)


def _with_fallback(base, parts):
    new = os.path.join(base, *parts)
    if parts and parts[0] in ITALIAN_NAMES and not os.path.exists(new):
        old = os.path.join(base, ITALIAN_NAMES[parts[0]], *parts[1:])
        if os.path.exists(old):
            return old
    return new


def migrate_data():
    """Moves the data with the Italian names from before 0.1.0 (profili, memoria, registri...) to the English names: it
    moves them, without copying or deleting anything. If the new folder already exists it moves into it the entries
    that are missing (in subfolders too); those with the same name stay in the old one. A folder in use stays where it
    is: data_folder still finds it. Called by the window and the command line at startup; returns the moved names."""
    moved_names = []
    for new, old in ITALIAN_NAMES.items():
        base = PROJECT_FOLDER if new == "components" else (DATA_ROOT or PROJECT_FOLDER)
        if _move(os.path.join(base, old), os.path.join(base, new)):
            moved_names.append(old)
    memory = os.path.join(DATA_ROOT or PROJECT_FOLDER, "memory")
    if _move(os.path.join(memory, "copie"), os.path.join(memory, "copies")):
        moved_names.append("copie")
    migrate_formats()
    return moved_names


FORMAT_BACKUP_SUFFIX = ".italian-keys"


def migrate_formats():
    """The files written by earlier versions, with Italian keys and codes, rewritten with the English names: game
    profiles and their check state, records of the official language and of the configurator, settings.json. A copy of
    each original stays next to it (FORMAT_BACKUP_SUFFIX). Only the files that PatchSmith alone writes: those that the
    translator started by the game also writes (memory/, services.json) and the files in the games are upgraded when
    they are read (legacy) and written with the new names the next time. Returns the rewritten files."""
    root = DATA_ROOT or PROJECT_FOLDER
    paths = [os.path.join(root, "settings.json")]
    for folder in ("profiles", "configurations", "languages"):
        paths += sorted(glob.glob(os.path.join(glob.escape(os.path.join(root, folder)), "*.json")))
    rewritten = []
    for path in paths:
        try:
            with open(path, "rb") as f:
                raw = f.read()
            data = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError):
            continue  # missing or damaged: the readers already deal with it
        new = legacy.upgrade(data)
        if new == data:
            continue
        try:
            if not os.path.exists(path + FORMAT_BACKUP_SUFFIX):
                adapter_webjson.write_atomic(path + FORMAT_BACKUP_SUFFIX, raw)
            text = json.dumps(new, ensure_ascii=False, indent=2)
            if b"\r\n" in raw:  # (as it was written: json.dump to a text file on Windows)
                text = text.replace("\n", "\r\n")
            adapter_webjson.write_atomic(path, text.encode("utf-8"))
            rewritten.append(path)
        except OSError:  # in use: read with the old names until the next startup
            pass
    return rewritten


def _move(src_lang, a):
    if not os.path.exists(src_lang):
        return False
    try:
        if not os.path.exists(a):
            os.rename(src_lang, a)
            return True
        if not (os.path.isdir(src_lang) and os.path.isdir(a)):
            return False
        for entry in os.listdir(src_lang):
            if not os.path.exists(os.path.join(a, entry)):
                os.rename(os.path.join(src_lang, entry), os.path.join(a, entry))
            elif os.path.isdir(os.path.join(src_lang, entry)):
                _move(os.path.join(src_lang, entry), os.path.join(a, entry))
        if not os.listdir(src_lang):
            os.rmdir(src_lang)  # (empty: everything is already in the new one)
        return True
    except OSError:  # in use (e.g. the local translator running): try again at the next startup
        return False


def capitalize_like(original, translated, dest, kept=()):
    """If the original starts with a capital letter, so does the translation (Google writes 'francese' for 'French').
    kept: the codes, names and words to type of the original (text.protect), which stay as they are also at the
    start."""
    if original[:1].isupper() and translated[:1].islower() and not any(
            translated.startswith(p) and not translated[len(p):len(p) + 1].isalpha() for p in kept if p):
        return language.upper(translated[:1], dest) + translated[1:]
    return translated


def _text_fingerprint(text):
    """The text reduced to lowercase letters and digits without accents (to recognize an adapted translation, also
    with oe or ss in place of other letters). The letters of every alphabet stay: without them all the texts in Russian
    or in Japanese would be the same one."""
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return without_substitutes(re.sub(r"[\W_]+", "", text).casefold())


_WORD = re.compile(r"[^\W\d_]{3,}")


def _to_translate(line):
    """A line must be translated if it contains at least one letter; not numbers with symbols and units (no
    word of at least 3 letters: "$5k", "+$0,01/s", "x 2", "1920 x 1080", "v1.0"), which the translator would ruin
    ("+0,01/secondo", without the dollar)."""
    if not line or not any(c.isalpha() for c in line):
        return False
    return not (any(c.isdigit() for c in line) and not _WORD.search(line))


def _hash_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_info(path):
    for suffix in INFO_SUFFIXES:
        try:
            with open(path + suffix, encoding="utf-8") as f:
                info = legacy.load(f)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return None
        return info if isinstance(info, dict) and info.get("original_hash") else None
    return None


def untranslated(path):
    """The game's file as it was before PatchSmith: its backup, or the file itself if PatchSmith has not translated it
    or the game has updated it since."""
    info = read_info(path) if os.path.exists(path + BACKUP_SUFFIX) else None
    if info and _hash_file(path) in [info["original_hash"]] + info.get("written_hashes", []):
        return path + BACKUP_SUFFIX
    return path


def save_info(path, info):
    trial.keep_out(path)
    adapter_webjson.write_atomic(
        path + INFO_SUFFIX, json.dumps(info, ensure_ascii=False, indent=2).encode("utf-8"))
    if os.path.exists(path + OLD_INFO_SUFFIX):  # old name: remove it (the game loaded it as a language)
        os.remove(path + OLD_INFO_SUFFIX)


def _remove_info(path):
    for suffix in INFO_SUFFIXES:
        if os.path.exists(path + suffix):
            os.remove(path + suffix)


def create_backup(path, extra=None):
    """Verified and atomic backup of the original. Returns the info just saved ('extra' is added to it
    before the single save). If something goes wrong no temporary file is left."""
    trial.keep_out(path)
    backup = path + BACKUP_SUFFIX
    temp_file = backup + adapter_webjson.TMP_SUFFIX
    info_saved = False
    before = None  # info that was already there (e.g. a game update): put back if something goes wrong
    for suffix in INFO_SUFFIXES:
        if os.path.exists(path + suffix):
            with open(path + suffix, "rb") as f:
                before = (suffix, f.read())
            break
    try:
        shutil.copyfile(path, temp_file)  # not copy2: the file's read-only flag must not pass to the backup
        with open(temp_file, "rb+") as f:
            os.fsync(f.fileno())
        fingerprint = _hash_file(path)
        if _hash_file(temp_file) != fingerprint:
            raise RuntimeError("Backup failed for %s (the copy differs from the original): nothing was changed."
                               % path)
        info = {"original_hash": fingerprint, "written_hashes": [], "created": [], "prior": []}
        info.update(extra or {})
        save_info(path, info)
        info_saved = True
        os.replace(temp_file, backup)
    except BaseException:
        to_remove = [temp_file] + ([path + INFO_SUFFIX] if info_saved else [])
        for p in to_remove:
            if os.path.exists(p):
                try:
                    os.chmod(p, stat.S_IREAD | stat.S_IWRITE)
                    os.remove(p)
                except OSError:
                    pass
        if before and info_saved:
            try:
                adapter_webjson.write_atomic(path + before[0], before[1])
            except OSError:
                pass
        raise
    return info


def _has_tag(path):
    if not path.lower().endswith((".html", ".htm")):
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return adapter_webui.SCRIPT_NAME in f.read()
    except OSError:
        return False


def restore_file(path, log):
    """Brings a game file back to the original using backup and info. Returns True if it acted."""
    trial.keep_out(path)
    backup = path + BACKUP_SUFFIX
    info = read_info(path)
    name = os.path.basename(path)
    if not info:
        if os.path.exists(backup):
            log("  ! %s: backup without information, leaving it in place (check it by hand)" % name)
        return False
    if info.get("archive"):  # a packed game: the backup is only what is needed to undo the change (see archive.py)
        return archive.restore(path, info, log)
    folder = os.path.dirname(path)
    if os.path.exists(backup):
        if _hash_file(backup) != info["original_hash"]:
            log("  ! %s: the backup doesn't match the recorded original, NOT using it (check it by hand)" % name)
            return False
        if not os.path.exists(path):
            log("  %s: The game has removed the file, I'm just deleting the backup" % name)
        else:
            current = _hash_file(path)
            if current in info.get("written_hashes", []) or _has_tag(path):
                with open(backup, "rb") as f:
                    adapter_webjson.write_atomic(path, f.read())
                if _hash_file(path) != info["original_hash"]:
                    log("  ! %s: restore not verified, the backup stays in place" % name)
                    return False
                log("  %s: Restored (identical to the original)" % name)
            elif current == info["original_hash"]:
                log("  %s: already original" % name)
            elif info.get("configurator") or info.get("created_only"):
                # file replaced by an update: the configurator's change is gone and the backup
                # (of an old version) is not needed: the file stays the new one
                log("  %s: updated by the game, PatchSmith's change is no longer there" % name
                    if info.get("configurator") else "  %s: Updated by the game (not modified by PatchSmith)"
                    % name)
            else:
                log("  ! %s: It has been changed after the translation (update or manual modification): I'll leave it "
                    "as is and keep the original in %s" % (name, os.path.basename(backup)))
                for other in info.get("created", []):
                    _remove_created(folder, other, info, log)
                return False
        os.remove(backup)
    for other in info.get("created", []):
        _remove_created(folder, other, info, log)
    for other in info.get("prior", []):
        p = os.path.join(folder, other)
        if os.path.exists(p):
            os.remove(p)
    _remove_info(path)
    return True


def _remove_created(folder, name, info, log):
    """Removes a file added by PatchSmith (e.g. local/italian.json). If it has been changed in the meantime (by hand,
    or it now belongs to someone else) it is not lost: it is set aside as <name>.patchsmith-modificato, which the game
    does not load."""
    p = os.path.join(folder, name)
    if not os.path.exists(p):
        return
    expected = (info.get("created_hashes") or {}).get(name)
    if expected and _hash_file(p) != expected:
        os.replace(p, p + ".patchsmith-modificato")
        log("  ! %s had been changed after the translation: removed from the game but kept as %s"
            % (name, name + ".patchsmith-modificato"))
        return
    os.remove(p)
    log("  %s: Removed (it was added by PatchSmith)" % name)


def remove_unfinished(folder):
    """Removes what an operation stopped halfway (PatchSmith or the PC closed in the middle of a write) left in the
    game's folder: the temporary files, which for a packed game are a whole copy of its archive, and the backup of an
    archive that had not been changed yet. (Those of adapter_xna go away with its folders: see its uninstall.)"""
    for root, _dirs, files in os.walk(folder):
        for f in files:
            path = os.path.join(root, f)
            try:
                if f.endswith(adapter_webjson.TMP_SUFFIX) and ".resources.dll" not in f.lower() or \
                        archive.unused_backup(path):
                    os.remove(path)
            except OSError:  # (in use: the next time)
                pass


def find_info(folder):
    """All the game's files that have a .patchsmith-info (that is, changed by us)."""
    found = set()
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in ("node_modules", ".git")]
        for f in files:
            for suffix in INFO_SUFFIXES:
                if f.endswith(suffix):
                    found.add(os.path.join(root, f[: -len(suffix)]))
    return sorted(found)


def _groups(texts, texts_limit, max_chars=None):
    """Texts split into groups (one request to the translator each, the translation memory is saved after each
    group)."""
    groups, group, chars = [], [], 0
    for t in texts:
        if group and (len(group) >= texts_limit or
                       (max_chars and chars + len(t) + 1 > max_chars)):
            groups.append(group)
            group, chars = [], 0
        group.append(t)
        chars += len(t) + 1
    if group:
        groups.append(group)
    return groups


SAY_WHO = ("rpgmaker", "tyrano")  # the formats that write who speaks next to the sentences (and Ren'Py, see auto.py)


def _core_contexts(split_parts, cores, contexts):
    """The context of each line to translate: that of the text it comes from; of the official translations the
    matching line is given if they have the same number of lines, the whole text if there is only one line, nothing if
    it is unknown which piece matches (with the whole text the translator would add sentences that are not there)."""
    by_core = {}
    for text, parts in split_parts.items():
        context = contexts.get(text)
        if not context:
            continue
        lines = [n for _, n, _ in parts if n]
        for i, n in enumerate(lines):
            if n in by_core or not _to_translate(n):
                continue
            selected = {}
            for code, r in (context.get("references") or {}).items():
                lines_r = [x.strip() for x in r.split("\n") if x.strip()]
                if len(lines_r) == len(lines):
                    selected[code] = lines_r[i]
                elif len(lines) == 1:
                    selected[code] = " ".join(lines_r)
            by_core[n] = {"key": context.get("key"), "references": selected,
                             "width": context.get("width") if len(lines) == 1 else None,
                             "space": context.get("space") if len(lines) == 1 else None,
                             "do_not_use": context.get("do_not_use")}
            if context.get("sentence") and context.get("width"):  # a description: each line has its share of the room
                by_core[n].update(sentence=True, width=max(1, context["width"] * len(n) // sum(map(len, lines))))
    return [by_core.get(n) for n in cores]


def shared_path(orig, dest):
    """Translation memory shared by all games for short texts (menus and buttons: 'options', 'back', 'press any
    key')."""
    return data_folder("memory", "comune.%s-%s.json" % (orig, dest))


def _is_short(text):
    """Text for the shared translation memory: one line, 1 to 4 words, at most 40 characters, with at least one
    letter. Long sentences almost never repeat identically across different games."""
    return "\n" not in text and len(text) <= 40 and 1 <= len(text.split()) <= 4 and any(c.isalpha() for c in text)


MAX_LABEL_WORDS = 3  # short labels (buttons, menu entries): up to 3 words...
MAX_LABEL_CHARS = 30  # ...and 30 characters


def short_label(text):
    """True for a button or menu text: one line, 1 to 3 words, at most 30 characters, with letters."""
    t = (text or "").strip()
    return bool(t) and "\n" not in t and len(t) <= MAX_LABEL_CHARS and \
        1 <= len(t.split()) <= MAX_LABEL_WORDS and any(c.isalpha() for c in t)


def label_space(original, references=(), space=None):
    """The space of a short label, in 'visual' characters (backend._weight: a Chinese character counts as two and a
    half), rounded up: 1.3 times the original plus 2, or the game's longest official translation
    (of one line) or the longest line of its versions ('space', GameMaker), if those are more.
    If the game says nothing about its space (no official translation): only translations at least twice as long
    and 7 characters longer ('Credits' -> 'Ringraziamenti', 'Slider' -> 'Dispositivo di scorrimento'). On real
    translation memories the 1.3 rule alone flagged 15-30% of the labels, even the ordinary 'Statistiche' and
    'Combattimento'; this way it is 3-8%, the obvious cases."""
    x = _weight(original.strip())
    maximum = 1.3 * x + 2
    officials = [_weight(r.strip()) for r in references or () if isinstance(r, str) and r.strip()
                 and "\n" not in r.strip()]
    if officials or space:
        maximum = max([maximum, space or 0] + officials)
    else:
        maximum = max(maximum, 2 * x - 1, x + 6)
    return math.ceil(maximum - 1e-9)


def memory_path(profile, test=False):
    return data_folder("memory", "%s.%s%s.json" % (
        profile["name"], profile["target_language"], ".prova" if test else ""))


def carry_fixes(profile, log=print):
    """A game already translated into the other variety of Portuguese or Spanish ('pt', and now 'pt-BR'): each variety
    has its own translation memory (the previous one stays as it is, for who goes back to it), but the fixes made by
    hand come along, when the new one does not exist yet. Next to them, in .automatiche.json, the machine translation
    they replaced: so they are still recognized as fixes (and never touched). Returns how many."""
    dest, new = profile["target_language"], memory_path(profile)
    if os.path.exists(new):
        return 0
    for other in language.NAMES:
        if not language.same_language(other, dest) or language.same_variety(other, dest):
            continue
        old = memory_path(dict(profile, target_language=other))
        tail = ".automatiche.json"
        try:
            memory, machine = shared_file.read_json(old), shared_file.read_json(old[:-len(".json")] + tail)
            fixes = {t: v for t, v in memory.items() if isinstance(v, str) and v.strip()
                     and isinstance(machine.get(t), str) and machine[t] != v}
            if not fixes:
                continue
            shared_file.save_merging(new[:-len(".json")] + tail, {t: machine[t] for t in fixes}, {})
            shared_file.save_merging(new, fixes, {})
        except FileNotFoundError:
            continue
        except (OSError, ValueError, AttributeError) as e:  # damaged or in use: translated from scratch
            log("  ! I couldn't read the translations in %s (%s)" % (language.label(other), e))
            continue
        log("  Corrections made by hand in %s, kept in %s too: %d" % (language.label(other), language.label(dest),
                                                                     len(fixes)))
        return len(fixes)
    return 0


def problems_path(profile, test=False):
    """A game's texts with a problem (memory/<game>.<language>.problemi.json): {text: {reason, where,
    attempts, when, ...}}. 'where': 'translation' (no valid translation, not even after the new attempts),
    'game' (the saved translation cannot be written to the game: different form, characters the fonts lack),
    'memory' (the saved translation does not pass the current checks and redoing it did not succeed), 'length'
    (short label longer than its space even after asking for a shorter one, see Project._shorten: shown in "Fix
    translations", list "Too long"). 'attempts': the translator passes already made for that text; they decide the
    seeds of the local translator (see backend.Local._attempts): each round, even in another run, asks new
    questions."""
    return memory_path(profile, test)[:-len(".json")] + ".problemi.json"


def shared_origin_path(orig, dest):
    """Where each entry of the shared translation memory comes from: {text: {backend, model, version, game, by_hand}}.
    Entries without one (put there by previous versions, which copied all the short texts into it) are used only if
    they pass the current checks (see valid_shared_entry)."""
    return shared_path(orig, dest)[:-len(".json")] + ".origine.json"


def protected_pattern(terms):
    """The expression that finds the game's codes and names in a text (like text.protect), or None."""
    terms = [t for t in terms or () if t]
    if not terms:
        return None
    return re.compile(r"(?<![^\W\d_])(?:%s)(?![^\W\d_])" % "|".join(
        re.escape(t) for t in sorted(terms, key=len, reverse=True)))


def lost_names(original, translated, pattern):
    """The names (or codes) of the original that are no longer in the translation (e.g. 'Cup Dog Games' translated)."""
    if pattern is None:
        return []
    return sorted(collections.Counter(pattern.findall(original)) - collections.Counter(pattern.findall(translated)))


def entry_problems(original, translated, dest, pattern=None, references=()):
    """Why a saved translation is not good (empty = it is fine): the checks of the local translator
    (backend.translation_problems: letters of another language, numbers, line breaks...), a game name translated, an
    official translation of another language copied."""
    if not isinstance(translated, str) or not translated.strip():
        return ["empty"]
    if pattern is not None and _unchanged(original, translated) and \
            not _to_translate(pattern.sub("", protect(original)[0]).replace("[[", "").replace("]]", "")):
        return []  # only the game's names and codes ('Cult Of The Lamb'): they stay as they were on purpose
    problems = translation_problems(original, translated, dest)
    if dest.split("-")[0] in language._WORDS and not _unchanged(original, translated) and \
            language.obvious_language(words_only(translated), dest):  # e.g. left in English or came out in Spanish
        problems.append("in another language")
    if lost_names(original, translated, pattern):
        problems.append("translated name")
    if "placeholders" not in problems and not plurals.same(original, translated):  # (versions before 0.16.0)
        problems.append("placeholders")
    # only for sentences: a word identical in the two languages is normal ('Oro' in Spanish and in Italian, 'Ferro' in
    # Portuguese), and the local translator accepts it if it says it again without the official translations in view
    if references and len(re.findall(r"[^\W\d_]+", translated)) >= 3 and not _unchanged(original, translated) and \
            any(r and _unchanged(r, translated) for r in references):
        problems.append("copied reference")
    return problems


def valid_shared_entry(text, translated, dest, origin=None, pattern=None):
    """True if an entry of the shared translation memory can be used for a game: with its origin (put there by this
    version, or fixed by hand) it is enough that it does not translate a game name, that the forms of its plurals are
    still there, and that the translator did not make up a vulgar word (older versions did not notice); without it, it
    must also pass the current checks (entry_problems)."""
    if not isinstance(translated, str) or not translated.strip() or not plurals.same(text, translated):
        return False
    if origin:
        return not lost_names(text, translated, pattern) and (
            origin.get("by_hand") or not vulgar.invented(text, translated, dest))
    return not entry_problems(text, translated, dest, pattern)


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _adapt_tmp(translated, original, allowed, excluded, dest):
    """(translation with only the characters the TextMeshPro fonts can draw, '') or (None, characters that cannot
    be replaced). allowed: the fonts' characters (font_unity; None if unknown); excluded: those the game said it
    does not have (Unity log): replaced only with ASCII characters if nothing is known about the fonts."""
    if allowed is not None:
        item_set = Filter(allowed, excluded, original)
        if all(c in item_set or c in "\r\n" for c in translated):
            return translated, ""
        is_ready = adapt_chars(translated, item_set, dest)
        if is_ready is not None and any(c.isalpha() for c in is_ready):
            return is_ready, ""
        return None, undrawable(translated, item_set, dest)
    is_ready = adapt_without(translated, excluded, dest)
    if is_ready is not None and any(c.isalpha() for c in is_ready):
        return is_ready, ""
    return None, "".join(c for c in dict.fromkeys(translated)
                         if c in excluded and adapt_without(c, excluded, dest) is None)


class Project:
    def __init__(self, profile_path, log=print, test=False):
        self.profile_path = os.path.abspath(profile_path)
        self.profile = legacy.upgrade(self._read_json(self.profile_path, None, "profile"))
        self.log = log
        self.memory_path = memory_path(self.profile, test)
        self.test = test
        self.memory = self._read_json(self.memory_path, {}, "translation file")
        # the translation memory is also written by the translator started by the game: only our own changes are saved
        self._memory_file = shared_file.MergingFile(self.memory_path, self.memory)
        # for the outcome of the operation (see outcome.py): why the translation stopped and what apply() wrote
        self.translation_outcome = None  # None, "TRANSLATOR_BLOCKED" or "NOTHING_TO_DO"
        self.translation_reason = ""
        self.last_apply = None  # {ok, missing, examples, discarded, writes, is_open}
        # for the live translator (xunity_service): the translator error that stopped the last translation and
        # the last translated group ({split, protected, mapping, fallen_back}), to build a fallback answer
        self.last_error = None
        self.last_group = None
        # False in the live translator (xunity_service): one sentence at a time while playing, no second rounds,
        # no revalidation nor problemi.json (its diary notes the rejected sentences)
        self.recovery = True
        self._counted = True  # the window shows how much of the translation is done (see progress)
        self._min_round = {}  # {text: round}: saved translations to redo already count one round (see _rounds)
        self.last_failed = []  # texts of the last translation left without a valid translation (after new rounds)
        self.redone = 0  # saved translations redone in the last translation (suspect or unfit for the game)
        # labels asked shorter and shortened, and those noted as too long (see _shorten), over the whole
        # operation (translate() may translate twice)
        self.shortened = self.long_noted = 0
        self.problems_path = problems_path(self.profile, test)
        self._problems = self._read_problems()
        self._problems_file = shared_file.MergingFile(self.problems_path, self._problems)
        self._machine = None  # read when needed (_read_machine)
        self._fast = None  # (_read_fast)
        # for whom the current lines are translated, the lines already translated for each of them, the texts where only
        # the words for them can change, and True while the user has the translations made from scratch
        self._person, self._cores_of, self._only_words, self._from_scratch = None, {}, set(), False
        self.received = None  # what a shared translation gave to the last translation (see shared_translation.take)
        self._names = ()  # game names not to translate, for the texts of this translation (_prepare_names)
        self._glossary = glossary.Glossary()  # the user's terms for this game (_prepare_names reads them)
        self._typed = None  # the words to type, in the texts that say them (typed_in)
        self.origin = None  # the language of the game, once it is known (translate)
        self.still_in = self.profile.get("still_in")  # that of what is left, in a game translated in part (_in_part)
        self._same = {}  # the names of the game that the next lines must say as elsewhere (see same_names.settle)
        self.same_names = set()  # the texts redone for them, and those that came from the memory of all the games
        self._from_shared, self._names_notes, self._live_names, self._user_chose = set(), None, None, False
        # the texts with a translation by numbered series, and the best of each series (see series.ready)
        self._series, self._series_best = None, {}
        self._succeeded, self._min_round, self._cores_ok = set(), {}, {}  # (of each translation: see translate_texts)
        self._from_fixes = set()  # the texts that came from a fix made by hand in another game
        self._who = None  # the main character is a woman or a man, if the user said it (_prepare_names reads it too)
        self._characters, self._lines_of = {}, {}  # the same for who speaks: {name: who they are}, {text: [names]}
        self._chosen = {}  # those of _characters that the user chose: the others are recognized from the game's texts
        self._said_to = {}  # {text: "woman" or "man"}: the translations made for them (see main_character)
        self._for_someone = set()  # the texts translated now for them, not yet in _said_to
        self._common_words = None
        self._migrate_old_state()
        # invisible characters inserted by Google in translations of previous versions: remove them
        cleaned_entries = {k: clean(v) for k, v in self.memory.items() if isinstance(v, str) and clean(v) != v}
        if cleaned_entries:
            self.memory.update(cleaned_entries)
            self._save_memory()

    @staticmethod
    def _read_json(path, default, description):
        try:  # (retries if another program is saving it right now: see shared_file)
            return shared_file.read_json(path)
        except FileNotFoundError:
            if default is None:
                raise
            return default
        except ValueError as e:
            raise RuntimeError("The %s is not a valid JSON: %s (%s). Please correct it and try again." % (
                description, path, e)) from e

    def _migrate_old_state(self):
        """Versions 0.1-0.2 kept the fingerprints in profili/<name>.stato.json: move them into the game."""
        old = os.path.splitext(self.profile_path)[0] + ".stato.json"
        if not os.path.exists(old) or trial.running():  # (a trial leaves it for the first translation)
            return
        state = legacy.upgrade(self._read_json(old, {}, "status file"))
        for rel, data in state.get("file", {}).items():
            path = self._game_path(rel)
            if os.path.exists(path + BACKUP_SUFFIX) and not read_info(path) and data.get("original_hash"):
                created = [os.path.basename(c) for c in data.get("created", [])]
                save_info(path, {"original_hash": data["original_hash"],
                                      "written_hashes": [h for h in [data.get("hash_scritto")] if h],
                                      "created": created, "prior": []})
        os.remove(old)

    def _save_memory(self):
        """Saves the new (or changed or removed) translations and takes those saved in the meantime by others (e.g. the
        translator started by the game): see shared_file."""
        self._memory_file.save(self.memory)

    def _read_problems(self):
        """The texts with a problem (see problems_path). The user never writes the file: if it is damaged it
        starts over from scratch (on save the damaged copy stays in .illeggibile)."""
        try:
            data = legacy.upgrade_entries(shared_file.read_json(self.problems_path))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}

    def _save_problems(self):
        try:
            self._problems_file.save(self._problems)
        except OSError as e:
            self.log("  ! List of texts with problems not saved (%s)" % e)

    def problems(self):
        """Copy of the texts with a problem: {text: {reason, where, attempts, ...}} (see problems_path)."""
        return {k: dict(v) for k, v in self._problems.items()}

    def _mark_problem(self, text, **fields):
        """Records (or updates) the problem of a text. Always a new dictionary: MergingFile compares the entries with
        how they were, and a dictionary changed in place would not appear changed."""
        entry = dict(self._problems.get(text) or {})
        entry.update({k: v for k, v in fields.items() if v is not None})
        entry["when"] = _now()
        self._problems[text] = entry

    def _read_machine(self):
        """The machine translations (<memory>.automatiche.json): an entry of the translation memory equal to that
        one is a machine translation, a different one was fixed by hand (and is not touched). Not kept in the test
        memory."""
        if self._machine is None:
            self._machine = {} if self.test else \
                self._read_json(self._machine_path(), {}, "automatic translation file")
            self._machine_file = shared_file.MergingFile(self._machine_path(), self._machine)
        return self._machine

    def _read_fast(self):
        """{text: model} of the translations made by the local translator's Fast model (<memory>.fast.json): the
        Quality model can redo them (fast_texts). Those of versions before 0.7.2 are not noted."""
        if self._fast is None:
            path = self.memory_path[:-len(".json")] + FAST_SUFFIX
            self._fast = self._read_json(path, {}, "file of the Fast model's translations")
            self._fast_file = shared_file.MergingFile(path, self._fast)
        return self._fast

    def _local_model(self):
        """The model of the local translator in use; None for the other translators."""
        b = getattr(self, "_current_backend", None)
        b = getattr(b, "_backend", b)  # (as in _provenance)
        return getattr(b, "key", None) if getattr(b, "name", None) == "local" else None

    def _note_fast(self, texts):
        """The texts just translated enter the Fast model's list, or leave it if another translator made them. Those
        where only the words for who speaks or listens changed stay as they were."""
        model = self._local_model()
        from . import ollama
        fast = self._read_fast()
        changed = [t for t in texts if t in self._succeeded and t not in self._only_words and
                   (t in fast) != (model in ollama.FAST)]
        for t in changed:
            if model in ollama.FAST:
                fast[t] = model
            else:
                del fast[t]
        if changed:
            try:
                self._fast_file.save(fast)
            except OSError as e:
                self.log("  ! Fast model's translations not recorded (%s)" % e)

    def _forget_fast(self, texts):
        """These translations are no longer the Fast model's."""
        fast = self._read_fast()
        if [t for t in texts if fast.pop(t, None) is not None]:
            try:
                self._fast_file.save(fast)
            except OSError as e:
                self.log("  ! Fast model's translations not recorded (%s)" % e)

    def fast_texts(self):
        """The texts of the game whose translation is the Fast model's: not those fixed by hand, nor those that came
        from a shared translation, which someone may have fixed."""
        from . import shared_translation
        received = shared_translation.still_there(self.profile, self.memory, self.test)
        return [t for t in self._read_fast() if t not in received and (
            self.is_machine(t) or self.test and t in self.memory)]

    def is_machine(self, text):
        """True if the saved translation of the text is the machine translation (not fixed by hand)."""
        v = self.memory.get(text)
        return isinstance(v, str) and self._read_machine().get(text) == v

    def _game_path(self, rel):
        packed = archive.split(rel)
        if packed:  # a file inside the archive of a packed game: the one extracted from it (see _write_archives)
            return archive.workspace(self.profile["game_folder"], packed[0]).file(packed[1])
        return os.path.join(self.profile["game_folder"], *rel.split("/"))

    # --- originals and updates ----------------------------------------------------------------

    def _looks_translated(self, path, entry):
        """True if the file mostly contains our translations (that is, it is the translated file, changed by hand); None
        if it has too few texts to tell."""
        if not entry or entry.get("format") == "web-ui":
            return False
        share = 0.3
        try:
            if entry.get("format") == "lines":
                texts = [t for _, t in adapter_lines.read_file(path).units]
            elif entry.get("format") == "csv":
                f = adapter_csv.read_file(path)
                texts = [t for _, t in f.texts(self._column(f, entry))]
            elif entry.get("format") == "unity-tables":
                texts = [t for _, t in adapter_unity_loc.TablesFile(path, entry.get("language")).texts()]
            elif entry.get("format") == "unity-assets":
                texts = [t for _, t in adapter_unity_assets.AssetsFile(path, entry["language"]).texts()]
            elif entry.get("format") == "rpgmaker":
                texts = [t for _, t in self._rpgmaker_file(path, entry).texts()]
            elif entry.get("format") == "gamemaker-code" and entry.get("data_file"):  # (the program of the game)
                return gamemaker_native.translated(path)
            elif entry.get("format") == "gamemaker-code":
                texts = [t for _, t in gamemaker_code.read(path).texts()]
            elif entry.get("format") == "tyrano":
                texts = [t for _, t in adapter_tyrano.TyranoFile(path, self.profile.get("tyrano")).texts()]
            elif entry.get("format") == "gettext":
                with open(path, "rb") as f, open(path + BACKUP_SUFFIX, "rb") as g:
                    found, original = gettext_files.read(f.read()), gettext_files.read(g.read())
                if found.ours:
                    return True
                # it can be the developers' own translation, completed by an update: the usual words are the same
                before, share = {e.key: e.strings for e in original.entries}, 0.8
                texts = [t for e in found.entries if e.strings != before.get(e.key) for t in e.strings]
            else:
                texts = [t for _, t in self._extract_json(adapter_webjson.JSONFile(path).data, entry)]
        except (OSError, ValueError, LookupError, RecursionError, struct.error):  # (damaged, or no longer like that)
            return False
        # in the file the translations may be adapted to the game (lowercase, font characters, line breaks): only
        # letters and digits are compared, without accents and capitals
        texts = [_text_fingerprint(t) for t in texts]
        if len(texts) < 3:
            return None
        for memory in self._memories():
            translated_items = {_text_fingerprint(v) for v in memory.values() if isinstance(v, str)}
            originals = {_text_fingerprint(k) for k in memory}
            if sum(t in translated_items and t not in originals for t in texts) >= share * len(texts):
                return True
        return False

    def _memories(self):
        """The saved translations of the game: in the language of now, then in the others it was translated into."""
        yield self.memory
        for other in language.NAMES:
            if other != self.profile["target_language"]:
                try:
                    memory = shared_file.read_json(memory_path(dict(self.profile, target_language=other), self.test))
                except (OSError, ValueError):  # (most often there is none)
                    continue
                if isinstance(memory, dict):
                    yield memory

    def _original(self, path, update=True, entry=None):
        """Path of the file to extract the original texts from (None if the file no longer exists)."""
        if not os.path.exists(path):
            return None
        backup = path + BACKUP_SUFFIX
        if not os.path.exists(backup):
            return path
        info = read_info(path)
        if not info and _hash_file(backup) == _hash_file(path):
            info = {"original_hash": _hash_file(backup), "written_hashes": [], "created": [], "prior": []}
            if not trial.running():
                save_info(path, info)
        if not info:
            raise RuntimeError("For %s, there's a backup, but it doesn't contain its information: I can't verify if "
                               "it's reliable. Check manually (or delete the backup if the file is original)." % path)
        if _hash_file(backup) != info["original_hash"]:
            raise RuntimeError("The backup of %s doesn't match the recorded original: stopping." % path)
        current = _hash_file(path)
        if current == info["original_hash"] or current in info.get("written_hashes", []) or _has_tag(path):
            return backup
        # The translated file was changed by hand: the original stays the one in the backup (it is not lost)
        if self._looks_translated(path, entry):
            if update:
                self.log("  ! %s was modified by hand after the translation: rewriting it from the original (to fix a "
                         "translation, use 'Fix translations')" % os.path.basename(path))
            return backup
        # The file was changed by someone else: an update of the game (or of another mod).
        if not update:
            return path
        n = len(info.get("prior", [])) + 1
        old = "%s.%d" % (os.path.basename(backup), n)
        os.replace(backup, os.path.join(os.path.dirname(backup), old))
        keep = {k: info[k] for k in ("created", "created_hashes", "created_only") if k in info}
        try:
            create_backup(path, dict(keep, prior=info.get("prior", []) + [old]))
        except BaseException:
            os.replace(os.path.join(os.path.dirname(backup), old), backup)  # everything as it was
            raise
        self.log("  ! %s has changed (game update?): it's the new original, the previous one is in %s"
                 % (os.path.basename(path), old))
        return backup

    def accept_updates(self):
        """The text files changed by an update of the game after the translation: they become the new originals."""
        for entry in self.profile["file"]:
            if entry.get("format", "json") in ("json", "lines", "csv") and not archive.split(entry["path"]):
                try:
                    self._original(self._game_path(entry["path"]), entry=entry)
                except (OSError, RuntimeError, ValueError) as e:  # (it is said again when the file is translated)
                    self.log("  ! %s" % e)

    def _load(self, entry, update=True):
        """(object, [(position, text)]) for the entry; (None, None) if the file no longer exists. Of a game that is
        already partly in the chosen language, only the texts of the rest."""
        f, units = self._load_all(entry, update)
        return f, [u for u in units if self.to_do(u[1])] if units and self.still_in else units

    def to_do(self, text):
        """False for a text that someone had already translated before PatchSmith (see language.left_in)."""
        return not self.still_in or text in self.memory or \
            language.still_in(text, self.still_in, self.profile["target_language"])

    def _in_part(self, code):
        """Notes in the profile the language of what is left of a game translated only in part (None: it is not one),
        for "Reapply" and "Fix translations"."""
        self.still_in = code
        if self.profile.get("still_in") != code:
            self.profile["still_in"] = code
            if code is None:
                del self.profile["still_in"]
            adapter_webjson.write_atomic(self.profile_path, json.dumps(
                self.profile, ensure_ascii=False, indent=2).encode("utf-8"))

    def _load_all(self, entry, update=True):
        path = self._game_path(entry["path"])
        source = self._original(path, update, entry)
        if source is None:
            return None, None
        if entry.get("format", "json") == "web-ui":
            if "texts" in entry:  # (RPG Maker and TyranoScript: see auto._page_entry)
                return None, [(None, t) for t in entry["texts"]]
            texts = adapter_webui.extract_texts(os.path.dirname(path), self._once)
            known = set(texts)  # then the names that stay in the original in the JSON files (see web_names)
            texts += [t for t in entry.get("names", ()) if adapter_webui.normalize(t) not in known]
            return None, [(None, t) for t in texts]
        if entry.get("format") == "lines":
            f = adapter_lines.read_file(source)
            return f, f.texts()
        if entry.get("format") == "csv":
            f = adapter_csv.read_file(source)
            return f, f.texts(self._column(f, entry))
        if entry.get("format") == "unity-tables":
            f = adapter_unity_loc.TablesFile(source, entry.get("language"))
            return f, f.texts()
        if entry.get("format") == "unity-assets":
            f = adapter_unity_assets.AssetsFile(source, entry["language"])
            return f, f.texts()
        if entry.get("format") == "rpgmaker":
            f = self._rpgmaker_file(source, entry)
            return f, f.texts()
        if entry.get("format") == "gamemaker-code":
            f = self._gamemaker_code(source, entry)
            return f, f.texts()
        if entry.get("format") == "tyrano":
            f = adapter_tyrano.TyranoFile(source, self.profile.get("tyrano"))
            return f, f.texts()
        f = adapter_webjson.JSONFile(source)
        return f, self._extract_json(f.data, entry)

    def _rpgmaker_file(self, path, entry):
        """The RPG Maker data file (or its backup, in 'path') with what is known of the game (profile["rpgmaker"])."""
        return adapter_rpgmaker.open_file(path, self.profile.get("rpgmaker"), entry["path"])

    def _gamemaker_code(self, path, entry):
        """The texts of the code of a data.win (gamemaker_code.CodeTexts), kept until the file changes: it takes some
        seconds, and it is needed to translate and then to write. Or those of the program of the game, with YYC."""
        if entry.get("data_file"):
            return gamemaker_native.read(path, untranslated(self._game_path(entry["data_file"])))
        info = os.stat(path)
        key = (os.path.normcase(path), info.st_size, info.st_mtime_ns)
        if getattr(self, "_code_texts", (None, None))[0] != key:
            self._code_texts = (key, gamemaker_code.read(path))
        return self._code_texts[1]

    def _once(self, message):
        """Writes a message to the log only once (the files are read several times: translation, writing)."""
        seen = self.__dict__.setdefault("_detti", set())
        if message not in seen:
            seen.add(message)
            self.log(message)

    @staticmethod
    def _column(f, entry):
        """The index of the column to translate of a CSV table (entry["column"]: its name in the header)."""
        i = f.column(entry.get("column"))
        if i is None:
            raise adapter_csv.CSVError("the column '%s' no longer exists in the table" % entry.get("column"))
        return i

    @staticmethod
    def _raw_json(data, entry):
        """[(position, text as it is in the file)]: in localization files every value with letters is a text. Without
        the names that the game looks up (see web_names). In a story written in ink, the text of each string."""
        if entry.get("ink"):
            return adapter_ink.texts(data)
        readable = adapter_gamemaker.localization_text if entry.get("localization") else is_readable_text
        keep = set(entry.get("keep", ()))
        texts = adapter_webjson.extract(data, entry["include"], readable)
        return [(p, t) for p, t in texts if t not in keep or p[-1:] == (t,)]  # ({"Start": "Start"} is never a name)

    @classmethod
    def _extract_json(cls, data, entry):
        """[(position, text to translate)]: with the game's conventions (line break '*', symbol at paragraph start)
        the text is normalized (whole sentences, paragraphs on separate lines)."""
        raw_texts = cls._raw_json(data, entry)
        if entry.get("line_break") or entry.get("bullet"):
            return [(p, adapter_gamemaker.normalize_line_breaks(t, entry.get("line_break"), entry.get("bullet")))
                    for p, t in raw_texts]
        return raw_texts

    def _prepare_write(self, path, data_bytes):
        """Backup (once) and recording of the fingerprint BEFORE writing."""
        info = read_info(path) if os.path.exists(path + BACKUP_SUFFIX) else None
        if info is None:
            info = create_backup(path)
        fingerprint = _hash_bytes(data_bytes)
        writes = [h for h in info.get("written_hashes", []) if h != fingerprint] + [fingerprint]
        info["written_hashes"] = writes[-MAX_FINGERPRINTS:]
        info["patchsmith_version"] = __version__  # which version wrote it (for future checks)
        save_info(path, info)
        return info

    # --- commands -------------------------------------------------------------------------------

    @property
    def codes(self):
        """Words of the game not to translate (font icons, e.g. 'EP' and 'H' in Forager), from all entries."""
        return sorted({c for v in self.profile.get("file", []) for c in v.get("codes", [])})

    def _prepare_names(self, texts=()):
        """The game names not to translate for this translation (profile["do_not_translate"]: studio and title, see
        names.py). A one-word name that also appears in lowercase in the game's texts ('Control') is an ordinary word
        and is translated: the texts to translate and those already in the translation memory are looked at. The terms
        of the user's glossary (read here) that stay as they are, are names too."""
        names_in, dest = same_names.fixed_names(self), self.profile["target_language"]
        try:
            self._glossary = glossary.Glossary(glossary.read(glossary.path(self.profile, self.test)), names_in, dest)
        except (OSError, ValueError) as e:
            self.log("  ! I can't read this game's glossary (%s): translating without it" % e)
            self._glossary = glossary.Glossary(names=names_in, dest=dest)
        items = self.profile.get("do_not_translate") or []
        names = ()
        if items:
            if self._common_words is None:
                self._common_words = game_names.common_words(self.memory)
            names = game_names.to_protect(items, self._common_words | game_names.common_words(texts))
        self._names = tuple(dict.fromkeys(tuple(names) + self._glossary.kept))
        vulgar.allow(self._glossary.terms.values())
        self._read_character()

    def _read_character(self):
        """The main character of the game and the others, if the user said who they are (for the others also if the game
        does: see speakers.in_use), and the translations made for them."""
        self._said_to = main_character.read(main_character.path(self.profile, self.test))
        self._said_file = shared_file.MergingFile(main_character.path(self.profile, self.test), self._said_to)
        who = self._said_to.get(main_character.CHOICE)
        effect = main_character.has_effect(self.profile.get("target_language"))
        self._who = who if effect else None
        self._characters, self._lines_of, self._chosen = {}, {}, {}
        if effect:
            file = speakers.path(self.profile, self.test)
            self._characters, self._lines_of = speakers.in_use(file)
            self._chosen = {n: kind for n, kind in speakers.read(file)[0].items() if n in self._characters}
        elif familiar.handles(self.profile.get("target_language")):
            self._lines_of = speakers.read(speakers.path(self.profile, self.test))[1]

    def _protected(self, text=None):
        """The game's codes and names to protect in the texts to translate (text.protect). text: the one (or its line)
        they are for, which may have words of its own (typed_in)."""
        codes = self.codes if hasattr(self, "profile") else []
        return tuple(sorted(set(codes) | set(getattr(self, "_names", ())) | set(self.typed_in(text) if text else ())))

    def typed_in(self, text):
        """The words of a text, or of one of its lines, that the player has to type as they are: see typed_words."""
        if getattr(self, "_typed", None) is None:
            self._typed = {}
            known = getattr(self, "profile", {}).get("typed_words") or {}
            for whole, words in known.get("kept") or ():
                for piece in {whole, *(line for _, line, _ in split_lines(whole))}:
                    inside = {w for w in words if w in piece}
                    if inside:
                        self._typed.setdefault(piece, set()).update(inside)
        return self._typed.get(text, ())

    def set_typed(self, known):
        """The words to type as they are in the game now (typed_words.profile_entry, or None)."""
        typed_words.note(self.profile, known)
        self._typed = None

    def pattern_of(self, text, pattern):
        """'pattern' (the protected_pattern of _protected) for this text, with the words to type that it has."""
        return protected_pattern(self._protected(text)) if self.typed_in(text) else pattern

    def _broken(self, text, translated):
        """Glossary.broken, without the terms that in this text are the word to type."""
        absent, version = self._glossary.broken(text, translated)
        kept = [w.casefold() for w in self.typed_in(text)] if absent else ()
        return [n for n in absent if not any(n.casefold() in w or w in n.casefold() for w in kept)], version

    def _outside_glossary(self, text):
        """The terms of the user's glossary that the saved translation of a text does not use, if it is a machine
        translation not yet redone with these same terms."""
        v = self.memory.get(text)
        if not self._glossary or not self.is_machine(text):
            return []
        absent, version = self._broken(text, v)
        problem = self._problems.get(text) or {}
        return [] if absent and problem.get("glossary") == version and problem.get("value") == v else absent

    def _why_outside(self, absent, listed=""):
        """The reason for redoing a translation without these terms: of the glossary, or names fixed by hand."""
        if any(n in self._glossary.terms for n in absent):
            return "it doesn't use your glossary (%s)" % listed if listed else "it doesn't use your glossary"
        return "it says a name differently from your correction (%s)" % listed if listed else OTHER_NAME

    def _someone_known(self):
        """True if the user said who the main character, or another one, is."""
        return bool(getattr(self, "_who", None) or getattr(self, "_characters", None))

    def _persons(self, text, orig, characters=None):
        """For whom a text is translated (main_character.persons), if the user said who they are: the main character, if
        the text can be said to them, and who says it. None if nobody. characters: instead of self._characters."""
        characters = self._characters if characters is None else characters
        if not self._someone_known():
            return None
        speaker = None
        if characters:  # (said by more than one: only if they are all the same)
            kinds = {characters.get(n) for n in self._lines_of.get(text) or ()}
            speaker = kinds.pop() if len(kinds) == 1 else None
        listener = None
        if self._who and speaker != speakers.MAIN and main_character.addressed(text, orig):
            listener = self._who
        speaker = self._who if speaker == speakers.MAIN else speaker
        if speaker and not main_character.about_speaker(text, orig):
            speaker = None
        return main_character.persons(listener, speaker)

    def note_speakers(self, said, actors=None, texts=()):
        """Saves who says each sentence of the game, if the words change with it in this language, and who of them is a
        woman or a man, if the game says it. said: the (text, name) of the readers (see speakers.py); texts: all those
        of the game."""
        effect = main_character.has_effect(self.profile.get("target_language"))
        if not effect and not familiar.handles(self.profile.get("target_language")):
            return
        lines = self._lines_of = speakers.collect(said, actors)
        if trial.running():  # (nothing is written)
            return
        texts, file = list(texts) or list(lines), speakers.path(self.profile, self.test)
        found = people.recognize(texts, lines, self.origin or self.source_language(texts), actors) if effect else {}
        try:
            speakers.save(file, lines=lines, found=found)
        except OSError as e:
            self.log("  ! Characters of the game not recorded (%s)" % e)
            return
        chosen = speakers.read(file)[0]
        names = [[n for n, kind in found.items() if kind == k and n not in chosen] for k in main_character.CHOICES]
        if any(names):
            self.log("  " + FOUND % tuple(", ".join(some[:MAX_FOUND] + ["\u2026"] * (len(some) > MAX_FOUND)) or "-"
                                          for some in names))

    def says_who(self):
        """True if the game's engine writes who speaks next to the sentences."""
        return self.profile.get("engine") == "renpy" or any(
            entry.get("format") in SAY_WHO for entry in self.profile["file"])

    def read_speakers(self):
        """Reads the game only to know who speaks (for the "Glossary" window, if it is not known yet)."""
        if self.profile.get("engine") == "renpy":
            from . import adapter_renpy
            read = adapter_renpy.read_texts(adapter_renpy.Game(self.profile["game_folder"]),
                                            self.profile["target_language"])
            self.note_speakers(read.said, texts=read.sources())
            return
        said, actors, texts = [], {}, []
        for entry in self.profile["file"]:
            f, units = self._load(entry, update=False)
            if units and entry.get("format") in SAY_WHO:
                said += f.said()
                actors.update(f.actors())
                texts += [t for _, t in units]
        if said:
            self.note_speakers(said, actors, texts)

    def _ready_for_character(self, split_parts, protected, orig):
        """{line: {"plain": its saved translation}} of the texts already translated where only the words for who speaks
        or listens have to change: the rest of the sentence stays as it is. Not if it was made for someone who is no
        longer known: the words for them would stay."""
        output, dest = {}, self.profile["target_language"]
        for t, parts in split_parts.items():
            if self._from_scratch or self._min_round.get(t) or not self._outside_character(t, orig) or \
                    set(main_character.context(self._said_to.get(t))) - set(main_character.context(self._person)):
                continue
            saved = split_lines(self.memory[t])
            if len(saved) != len(parts):
                continue
            for (_, n, _), (_, v, _) in zip(parts, saved):
                if n in protected and v:
                    v, codes = protect(v, self._protected(n))
                    # with the same codes, in the same order, and as good as a new one must be
                    if codes == protected[n][1] and not glossary.missing(self._glossary.found(
                            protected[n][0]), v) and not translation_problems(protected[n][0], v, dest):
                        output[n] = {"plain": v}
            if all(n in output for _, n, _ in parts if n in protected) and self._local_model() in TURN_HY:
                self._only_words.add(t)
        return output

    def _made_for_someone(self):
        """True if some translations were made for a woman or for a man."""
        return any(t != main_character.CHOICE for t in self._said_to)

    def _outside_character(self, text, orig):
        """True if the saved translation is a machine one, made for a main character that is not the one chosen now."""
        return (self._someone_known() or text in self._said_to) and self.is_machine(text) and \
            self._persons(text, orig) != self._said_to.get(text)

    def _only_recognized(self, text, orig):
        """True if a saved translation is in _outside_character only because PatchSmith recognized who speaks: the user
        chose nothing else for it, and a service with charges does not do it again for this."""
        return self._said_to.get(text) == self._persons(text, orig, self._chosen)

    def _note_character(self, texts, orig, ready=()):
        """After a translation: for whom the texts said to the main character were translated. Those tried in vain are
        noted too, so that they are asked again only if the choice changes. ready: the texts that got their translation
        without the translator (user's glossary, memory shared among the games)."""
        if not self._someone_known() and not self._made_for_someone():
            return
        instructions = getattr(getattr(self, "_current_backend", None), "uses_context", False)
        failed = set(self.last_failed)
        for t in texts:
            if t in self._succeeded or t in failed and instructions:
                who = self._persons(t, orig) if instructions else None
                if who:
                    self._said_to[t] = who
                else:
                    self._said_to.pop(t, None)
        for t in ready:
            who = self._persons(t, orig)
            if who:
                self._said_to[t] = who
            else:
                self._said_to.pop(t, None)
        try:
            self._said_file.save(self._said_to)
        except OSError as e:
            self.log("  ! Translations for the main character not recorded (%s)" % e)

    def _note_by_hand(self, texts, orig):
        """The translations just fixed by hand for the main character: they are only of this game, also if the user
        changes the choice later."""
        before = dict(self._said_to)
        for t in texts:
            if self._persons(t, orig):
                self._said_to[t] = self._persons(t, orig)
            else:
                self._said_to.pop(t, None)
        if self._said_to != before:
            try:
                self._said_file.save(self._said_to)
            except OSError as e:
                self.log("  ! Translations for the main character not recorded (%s)" % e)

    def character_texts(self):
        """The texts of the translation memory translated for another main character than the one chosen now (see
        glossary_texts), for a translator that accepts instructions. Not those of the characters that PatchSmith
        recognized: they are not a choice of the user."""
        from . import shared_translation
        self._prepare_names()
        if not self._someone_known() and not self._made_for_someone():
            return []
        received = shared_translation.still_there(self.profile, self.memory, self.test)
        orig = self.source_language()
        return [t for t in self.memory if t not in received and self._outside_character(t, orig)
                and not self._only_recognized(t, orig)]

    def _note_glossary(self, texts):
        """After a translation: the machine translations without a term of the glossary (the translator was asked twice)
        are noted, with the version of the terms, so that they are redone only when the terms change; those that respect
        it now leave the list."""
        if not self.recovery:
            return
        has_changed, failed = False, set(self.last_failed)
        # a translator that takes no instructions was not asked for the names: another one can still be
        asked = getattr(getattr(self, "_current_backend", None), "uses_context", True)
        for t in texts:
            entry, v = self._problems.get(t) or {}, self.memory.get(t)
            if not self._glossary and not entry.get("glossary"):
                continue
            absent, version = self._broken(t, v) if self.is_machine(t) else ([], "")
            if absent and not asked and self._why_outside(absent) == OTHER_NAME:
                continue
            if absent and (t in self._succeeded or t in failed):
                terms = self._glossary.found(t)
                words = {} if entry.get("where") == "game" else {
                    "reason": self._why_outside(absent, ", ".join("%s = %s" % (n, terms[n]) for n in absent)),
                    "where": "memory"}
                self._mark_problem(t, value=v, glossary=version, **words)
                has_changed = True
            elif entry.get("glossary") and not absent:
                del self._problems[t]
                has_changed = True
        if has_changed:
            self._save_problems()

    def _to_redo(self, texts, dest, contexts=None, orig=language.AUTO):
        """The saved translations to redo, {text: reason}: they stay in the translation memory until a better one
        arrives (if the new translation fails, the previous one stays). Only machine translations (fixes made by
        hand are not touched):
        - that do not pass the current checks (entry_problems: letters of another language, numbers, different line
          breaks, a game name translated, an official translation of another language copied). Previous versions, and
          Google, did not have these checks;
        - that could not be written to the game (problemi.json, where 'game': form different from the original,
          characters the game's fonts lack): they are redone with the right instruction (see _with_fixes), unless it
          would be of no use (see _letters_settled).
        In addition a text that is only a game name ('Cup Dog Games') and is translated in the translation memory, even
        without a trace of the machine translation (memories of previous versions). After MAX_ATTEMPTS passes a
        translation is left as it is.
        With a translator that accepts instructions, also those that do not use a term of the user's glossary: once for
        each version of the terms (see _note_glossary), and those made for another main character (see
        _note_character: they are in self._for_character, and the translation can rightly stay the same)."""
        self._for_character = set()
        if not self.recovery:
            return {}
        machine = self._read_machine()
        pattern = protected_pattern(self._protected())
        names_pattern = protected_pattern(self._names)
        instructions = getattr(getattr(self, "_current_backend", None), "uses_context", False)
        charges = self._charges()
        useless = self._lacks_alphabet(dest)  # (once: it reads all the problems)
        redo = {}
        for t in texts:
            v = self.memory.get(t)
            if instructions and isinstance(v, str) and self._outside_glossary(t):
                redo[t] = self._why_outside(self._outside_glossary(t))
                continue
            if instructions and isinstance(v, str) and self._outside_character(t, orig) and not (
                    charges and self._only_recognized(t, orig)):
                self._for_character.add(t)
                continue
            if not isinstance(v, str) or (self._problems.get(t) or {}).get("attempts", 0) >= MAX_ATTEMPTS:
                continue
            if names_pattern and names_pattern.fullmatch(t.strip()) and v.strip() != t.strip() and \
                    (machine.get(t) == v or t not in machine):  # machine translation or from a previous version
                redo[t] = "game name translated"
                continue
            if machine.get(t) != v:
                continue
            problem = self._problems.get(t) or {}
            if problem.get("where") == "game" and problem.get("value") == v and not self._letters_settled(
                    v, problem, charges or useless):
                redo[t] = problem.get("reason") or "not suitable for the game"
                continue
            references = ((contexts or {}).get(t) or {}).get("references") or {}
            reasons = entry_problems(t, v, dest, self.pattern_of(t, pattern), list(references.values()))
            if reasons:
                redo[t] = "suspicious saved translation (%s)" % ", ".join(reasons)
        if redo:
            example = next(iter(redo))
            self.log("  %d saved translations aren't right (e.g. %r: %s): redoing them; if that fails, the previous "
                     "one stays" % (len(redo), example[:50], redo[example]))
        if self._for_character:
            from . import shared_translation
            self._for_character -= set(shared_translation.still_there(self.profile, self.memory, self.test))
        if self._for_character:
            self.log("  %d saved translations were made for another main character: redoing them"
                     % len(self._for_character))
            redo.update(dict.fromkeys(self._for_character, "made for another main character"))
        return redo

    def _charges(self):
        """True if the translator in use costs the user money."""
        return not getattr(getattr(self, "_current_backend", None), "free", True)

    def _letters_settled(self, v, problem, useless):
        """True if a translation that the game could not show for its letters is not to be asked again: now it can be
        written (an earlier version had nothing to put in their place), or asking is useless (it would cost money, or
        no other translation would do: see _lacks_alphabet)."""
        if not (problem.get("reason") or "").startswith("characters that the game's fonts can't draw: %s" % ""):
            return False
        refused = [c for c in v if c in (problem.get("do_not_use") or "")]
        return useless or bool(refused) and all(map(newly_replaced, refused))

    def _lacks_alphabet(self, dest):
        """True if the game's fonts do not have the alphabet of the language, judging by the translations that the game
        could not show (Russian in a game with Latin letters): asking for them without those letters makes no sense."""
        if adapter_renpy.draws(ASCII, dest):
            return False
        refused = [(self.memory.get(t), p["do_not_use"]) for t, p in self._problems.items()
                   if p.get("where") == "game" and p.get("do_not_use")]
        letters = {c for v, _ in refused if isinstance(v, str) for c in v if c.isalpha()}
        lacking = {c for _, noted in refused for c in noted}  # (not a few rare letters, in a font that has the others)
        return 2 * len(letters & lacking) > len(letters) and not adapter_renpy.draws(Filter(None, lacking), dest)

    def _with_fixes(self, texts, contexts):
        """The contexts for the local translator with the instructions for the texts whose translation could not be
        written to the game: the characters not to use (those the game's fonts cannot draw, or the game's line break
        sign written inside the sentence), or the characters that fit ('width': RPG Maker's descriptions). The labels
        noted as too long ('length', see _shorten), if re-translated (e.g. "Re-translate" in the "Too long" list), are
        requested with their space ('width')."""
        output = dict(contexts or {})
        for t in texts:
            problem = self._problems.get(t) or {}
            do_not_use = problem.get("do_not_use")
            if do_not_use:
                output[t] = dict(output.get(t) or {}, do_not_use=do_not_use)
            if problem.get("where") == "game" and isinstance(problem.get("width"), int):
                output[t] = dict(output.get(t) or {}, width=problem["width"], sentence=True)
            space = problem.get("space")
            if problem.get("where") == "length" and isinstance(space, int) and space > 0 and short_label(t):
                output[t] = dict(output.get(t) or {}, width=space)
        return output

    def _forget_without_codes(self, texts):
        """The saved translations that lost a code of the original (e.g. 'max H' translated 'massimo', without
        the heart icon) are redone: previous versions did not protect the codes."""
        if not self.codes:
            return
        pattern = re.compile(r"(?<![^\W\d_])(?:%s)(?![^\W\d_])" % "|".join(map(re.escape, self.codes)))
        dropped = 0
        for t in set(texts):
            v = self.memory.get(t)
            if isinstance(v, str) and sorted(pattern.findall(t)) != sorted(pattern.findall(v)):
                del self.memory[t]
                dropped += 1
        if dropped:
            self.log("  %d saved translations had lost a game icon (%s): redoing them"
                     % (dropped, ", ".join(self.codes)))
            self._save_memory()

    def _contexts(self, entry, units, dest):
        """{text: context} for the local translator: the key of the text in the file (without the final number: it is a
        hint, not a text to translate), the game's official translations (at most 3 languages) and the space
        they take (for short labels)."""
        # for Italian, Spanish and Portuguese together are too close: the model copied them ('saque', 'crânio')
        preferred = ("fr", "de", "es", "pl", "ru", "pt", "tr")
        if entry.get("format") == "csv":
            return self._csv_contexts(entry, units, dest, preferred)
        references = entry.get("references") or {}
        choices = [c for c in preferred if c in references and c.split("-")[0] != dest.split("-")[0]]
        choices += [c for c in sorted(references) if c not in choices and c.split("-")[0] != dest.split("-")[0]
                   and language.endonym(c)]
        data = {}
        for c in choices[:3]:
            try:
                data[c] = adapter_gamemaker.read_original(self._game_path(references[c]),
                                                            adapter_gamemaker._read_json)
            except (OSError, ValueError):
                continue
        limits = entry.get("limits") or {}
        output = {}
        for pos, text in units:
            if text in output or not isinstance(pos, tuple) or not pos:
                continue
            key = adapter_gamemaker.key_of(pos)
            ref = {}
            for c, d in data.items():
                v = adapter_gamemaker.at_path(d, pos)  # also inside the sections ('menu', '_play')
                if isinstance(v, str) and v.strip():
                    ref[c] = adapter_gamemaker.normalize_line_breaks(v, entry.get("line_break"),
                                                                     entry.get("bullet")) \
                        if entry.get("line_break") or entry.get("bullet") else v
            limit = limits.get(key)
            # 'space': the longest line of the game's versions, for one-line labels (see _shorten)
            output[text] = {"key": re.sub(r"[_\-.]?\d+$", "", key), "references": ref,
                             "space": limit[0] if limit and limit[1] == 1 else None}
        return output

    def _csv_contexts(self, entry, units, dest, preferred):
        """Like _contexts, for a CSV table: the key is the cell of the keys column, the official translations
        are the other columns of the same row (at most 3 languages)."""
        f = adapter_csv.read_file(self._original(self._game_path(entry["path"]), update=False, entry=entry))
        codes = [c for i, c in f.languages.items() if c.split("-")[0] != dest.split("-")[0]
                  and i != self._column(f, entry)]
        choices = [c for c in preferred if c in codes] + [c for c in codes if c not in preferred]
        choices = list(dict.fromkeys(choices))[:3]
        output = {}
        for pos, text in units:
            if text not in output:
                key = f.key_of(pos)
                output[text] = {"key": re.sub(r"[_\-.]?\d+$", "", key), "space": None,
                                 "references": f.references(pos, choices)}
        return output

    def translate(self, backend):
        orig = self.profile.get("source_language", language.AUTO)
        dest = self.profile["target_language"]
        texts, contexts, said, actors = [], {}, [], {}
        self.still_in = None
        for entry in self.profile["file"]:
            f, units = self._load(entry, update=not trial.running())
            texts += [t for _, t in units or []]
            if units and entry.get("format") in SAY_WHO:
                said += f.said()
                actors.update(f.actors())
            if units and entry.get("format") in ("rpgmaker", "tyrano"):  # what each text is, except for the dialogues
                for pos, t in units:
                    if f.key_of(pos):
                        contexts.setdefault(t, {"key": f.key_of(pos), "references": {}, "space": None})
            if units is not None and entry.get("format") == "rpgmaker":  # (see _ready_words)
                for t in f.engine_words():
                    contexts.setdefault(t, {"key": None, "references": {}, "space": None})["standard"] = True
            if units and entry.get("localization"):
                # key and official translations: to the local translator as context, and to recognize a copied
                # official translation among the saved ones (see _to_redo)
                for t, c in self._contexts(entry, units, dest).items():
                    contexts.setdefault(t, c)
        if orig == language.AUTO:
            orig, reason = language.detect(texts)
            self.log("Game language detected: %s" % language.label(orig))
            self.log(DETAIL + "  (language detected from: %s)" % reason)
            self._in_part(language.left_in(texts, orig, dest))
            if self.still_in:
                orig, texts = self.still_in, [t for t in texts if self.to_do(t)]
                self.log(IN_PART % (language.label(dest), len(set(texts)), language.label(orig)))
        else:
            self._in_part(None)
        self.origin = orig
        if orig.split("-")[0] == dest.split("-")[0]:
            name = language.already_label(orig, dest)
            self.log("The game is already in %s: nothing to translate." % name)
            self.translation_outcome = "NOTHING_TO_DO"
            self.translation_reason = "The game is already in %s: there's nothing to translate." % name
            interruption.check()
            return False if trial.running() else self.apply()
        if said:
            self.note_speakers(said, actors, texts)
        present = set(texts)
        old_files = [t for t in self._problems if t not in present]  # texts the game no longer has
        for t in old_files:
            del self._problems[t]
        if old_files:
            self._save_problems()
        failed = self.translate_texts(texts, backend, orig, dest, contexts)
        interruption.check()  # stopped during the last request: nothing is written to the game
        done = self.apply()
        # machine translations the game cannot show (different form, characters the fonts lack): another round
        # right away with the right instruction, only once
        redo = [t for t, info in self._refused.items() if self.is_machine(t)
                  and (self._problems.get(t) or {}).get("attempts", 0) < MAX_ATTEMPTS
                  and not self._letters_settled(self.memory[t], info, self._charges())]
        if redo and self.recovery and self.translation_outcome is None and not isinstance(backend, NotInstalled) and \
                not self._lacks_alphabet(dest):
            self.log("  %d translations can't be written to the game: redoing them right away with the right "
                     "instruction"
                     % len(redo))
            leading, redone = list(self.last_failed), self.redone
            self._counted = False  # (a few texts: the window's bar does not start again from zero)
            try:
                failed += self.translate_texts(redo, backend, orig, dest, contexts)
            except interruption.Interrupted as e:  # (how many are ready in the whole game, not in this round)
                e.translated, e.total = sum(1 for t in present if t in self.memory), len(present)
                raise
            finally:
                self._counted = True
            self.last_failed = list(dict.fromkeys(leading + self.last_failed))
            self.redone += redone
            interruption.check()
            done = self.apply()
        return done and not failed

    def active_names(self, texts=()):
        """The game names that stay as they are in the translation of these texts (see _prepare_names)."""
        self._prepare_names(texts)
        return self._names

    # --- fixes made with "Fix translations" (see corrections.py) ---------------------------------------

    def source_language(self, texts=None):
        """The game's language: that of the game profile, or detected from the texts (those given or those in the
        translation memory)."""
        orig = self.profile.get("source_language") or language.AUTO
        if orig == language.AUTO and self.still_in:
            return self.still_in
        if orig == language.AUTO:
            sample = list(texts) if texts is not None else list(self.memory)
            orig = language.detect(sample[:5000])[0] if sample else "en"
        return orig

    def fix(self, changes):
        """The translations fixed by hand with "Fix translations" ({text: translation}):
        - they go into the translation memory (saved with the lock, see shared_file: the sentences added in the
          meantime by the translator started by the game stay);
        - they leave problemi.json if they were left untranslated or suspect (now there is yours); those the game could
          not show stay until "Reapply" manages to write them;
        - the short texts go into the shared translation memory as fixes made by hand (see _shared_memory), even those
          that had no machine translation (e.g. left untranslated and translated by you).
        The machine translation stays in .automatiche.json: the fix is always recognized and never touched again. A
        text that was not there (left untranslated, or translated by a version that did not record the machine
        translations: for PatchSmith an entry without a record is a machine translation) enters it with the previous
        translation (empty if there was none), so it too counts as fixed by hand.
        Returns the texts whose translation in the translation memory changed."""
        changed = [t for t, v in changes.items() if isinstance(t, str) and isinstance(v, str) and v.strip()
                    and self.memory.get(t) != v]
        before = {t: self.memory.get(t) for t in changed}
        for t in changed:
            self.memory[t] = changes[t]
        if changed:
            self._save_memory()
        if changed and not self.test:
            machine = self._read_machine()
            annotated = {t: before[t] if isinstance(before[t], str) else "" for t in changed if t not in machine}
            # a word of the menus with an empty one would be only chosen (see chosen_by_user): this is a fix by hand
            ready = {t: menu_words.translation(t, self.profile["target_language"]) for t in changed
                     if not annotated.get(t, machine.get(t))}
            annotated.update({t: v for t, v in ready.items() if v and v != self.memory[t]})
            if annotated:
                machine.update(annotated)
                try:
                    self._machine_file.save(machine)
                except OSError as e:
                    self.log("  ! Automatic translations not recorded (%s)" % e)
        dropped = [t for t in changes if (self._problems.get(t) or {}).get("where") in ("translation", "memory")]
        for t in dropped:
            del self._problems[t]
        if dropped:
            self._save_problems()
        if self.test or not changed:
            return changed
        dest = self.profile["target_language"]
        orig = self.source_language()
        if orig.split("-")[0] == dest.split("-")[0]:
            return changed
        self._prepare_names()
        self._note_by_hand(changed, orig)
        shared = self._shared_memory(orig, dest)  # (also this game's earlier fixes made by hand)
        name, additions = self.profile.get("name"), 0
        for t in changed:
            v = self.memory[t]
            if not _is_short(t) or shared.get(t) == v:
                continue
            already = self._shared_origin.get(t) or {}
            # left as it is, or with a word to type: only in this game; in another one the main character can be another
            if v.strip() == t.strip() or t in self._said_to or self.typed_in(t):
                if t in shared and already.get("by_hand") and already.get("game") == name:  # (fixed before)
                    del shared[t], self._shared_origin[t]
                    additions += 1
                continue
            if already.get("by_hand") and already.get("game") != name:  # fixed by hand in another game: that one stays
                continue
            shared[t] = v
            self._shared_origin[t] = {"by_hand": True, "game": name, "version": __version__}
            additions += 1
        if additions:
            try:
                self._shared_file.save(shared)
            except OSError as e:
                self.log("  ! Shared memory not updated (%s)" % e)
                return changed
            self._save_origin()
        return changed

    def put_back(self, notes):
        """The machine translations that a re-translation or a fix had replaced ({text: note}, see
        corrections.previous) are again those of the game, and machine translations as before. The user chose them: a
        term of the glossary, or the main character, makes PatchSmith redo them only if that choice changes. Where the
        glossary leaves no choice (a text that is a term, a name that stays as it is) they count as fixed by hand:
        otherwise it would win at the next translation."""
        self._prepare_names()
        fast = self._read_fast()
        for t, note in notes.items():
            self.memory[t] = note["value"]
            if (self._problems.get(t) or {}).get("where") in ("translation", "memory"):  # (as in fix)
                del self._problems[t]
            fast.pop(t, None)
            if note.get("model"):
                fast[t] = note["model"]
        self._save_memory()
        self._save_problems()
        if not self.test:
            for t in notes:
                self._read_machine().pop(t, None)
            self._update_machine([t for t, note in notes.items() if note.get("machine")])
            self._unshare_fixes(notes)
        try:
            self._fast_file.save(fast)
        except OSError as e:
            self.log("  ! Fast model's translations not recorded (%s)" % e)
        self._succeeded, self.last_failed = set(notes), []
        self._note_glossary(notes)
        self._note_character((), self.source_language(), ready=notes)
        same_names.leave(self, notes, self.source_language())
        self.chosen_by_user(list(notes), self.source_language())
        against = [t for t in self.glossary_texts() if t in notes]
        if against and not self.test:
            self._read_machine().update(dict.fromkeys(against, ""))
            self._update_machine(())
            for t in against:
                self._problems.pop(t, None)
            self._save_problems()

    def _unshare_fixes(self, texts):
        """The fixes made by hand in this game to these texts, now taken back, are no longer for the other games."""
        orig, dest = self.source_language(), self.profile["target_language"]
        if orig.split("-")[0] == dest.split("-")[0]:
            return
        shared = self._shared_memory(orig, dest)
        mine = [t for t in texts if t in shared and (self._shared_origin.get(t) or {}).get("by_hand")
                and self._shared_origin[t].get("game") == self.profile.get("name")]
        for t in mine:
            del shared[t], self._shared_origin[t]
        if mine:
            try:
                self._shared_file.save(shared)
            except OSError as e:
                self.log("  ! Shared memory not updated (%s)" % e)
                return
            self._save_origin()

    def retranslate(self, texts, backend, orig, dest, contexts=None, round_=1, adapt=False):
        """Re-translates the given texts now, as requested with "Fix translations": also those already in the
        translation memory and those fixed by hand (the choice is the user's). If the new translation fails the previous
        one stays. round_: which round the local translator's seeds start from (1 or more = new seeds and slightly
        higher temperatures: the same question would give the same answer; 0 = the questions of the first round, for
        example with the other model). adapt: only for what the user chose later (glossary, characters): where the words
        for who speaks or listens are enough, the rest stays as it is. The new translations become machine translations
        (.automatiche.json) and the short texts go into the shared translation memory as in a normal translation.
        Returns (texts with a new translation, texts left as they were)."""
        unique = [t for t in dict.fromkeys(texts) if isinstance(t, str) and _to_translate(t)]
        self._prepare_names(unique)
        self._current_backend = backend
        self.redone = 0
        self.last_failed = []
        self._succeeded = set()
        shared = None
        if not self.test and orig != language.AUTO:
            shared = self._shared_memory(orig, dest)
        else:
            self._read_machine()
        before = {t: self.memory.get(t) for t in unique}
        self._min_round, self._from_scratch = dict.fromkeys(unique, round_) if round_ else {}, not adapt
        contexts = self._with_fixes(unique, contexts)
        self._user_chose = bool(round_)
        named = {t: before[t] for t in unique if adapt and
                 self._outside_glossary(t) and self._why_outside(self._outside_glossary(t)) == OTHER_NAME}
        self.log("Retranslating %d texts (%d characters)%s" % (len(unique), sum(len(t) for t in unique),
                                                         " with new prompts" if round_ else ""))
        try:
            self._translate_missing(unique, backend, orig, dest, contexts)
        finally:
            same_names.keep_better(self, named, orig, dest, contexts)
            succeeded = [t for t in unique if t in self._succeeded]
            new_lines = [t for t in succeeded if self.memory.get(t) != before.get(t)]
            if not self.test:
                self._update_machine(succeeded)
            self._note_fast(succeeded)
            if shared is not None:
                self._update_shared(shared, orig, dest, [t for t in new_lines if not self._in_glossary(t) and
                                                         t not in self.same_names and not self._persons(t, orig) and
                                                         not self.typed_in(t)], before)
            failed, has_changed = set(self.last_failed), False
            for t in unique:
                entry = self._problems.get(t)
                if t in self._succeeded:
                    if entry and entry.get("where") != "game":  # those unfit for the game are judged by apply()
                        del self._problems[t]
                        has_changed = True
                elif t in failed and not isinstance(self.memory.get(t), str):
                    # still without a translation: as in a normal translation (new seeds next time); a saved
                    # translation that could not be redone stays as it was, without being noted as suspect
                    # (the re-translation counts as one round, even with the seeds of a later round: see
                    # corrections.retranslate)
                    self._mark_problem(t, reason=self._failure_reasons.get(t) or "no valid translation",
                                         where="translation", attempts=max((entry or {}).get("attempts", 0),
                                                                          min(round_, 1)) + getattr(self, "_steps", 1))
                    has_changed = True
            if has_changed:
                self._save_problems()
            self._note_glossary(unique)
            self._note_character(unique, orig)
            self._min_round, self._from_scratch = {}, False
        return new_lines, [t for t in unique if t not in new_lines]

    def game_texts(self):
        """[(game profile entry, position, text to translate, text as it is in the file)] of the game files in the game
        profile, from the originals and without writing anything (for "Fix translations": the texts left untranslated
        and the space they have in the game). A file that cannot be read is skipped, with a line in the log."""
        output, self.engine_texts = [], set()  # (the words of RPG Maker: see _ready_words)
        for entry in self.profile.get("file", []):
            try:
                f, units = self._load(entry, update=False)
                if units is not None and entry.get("format") == "rpgmaker":
                    self.engine_texts.update(f.engine_words())
                raw_texts = dict(self._raw_json(f.data, entry)) if units and isinstance(f, adapter_webjson.JSONFile) \
                    else {}
            except (OSError, ValueError, KeyError, RuntimeError, UnicodeDecodeError) as e:
                self.log("  ! %s: I can't read it (%s)" % (entry.get("path"), e))
                continue
            for pos, t in units or []:
                if isinstance(t, str):
                    output.append((entry, pos, t, raw_texts.get(pos, t)))
        return output

    def translate_texts(self, texts, backend, orig, dest, contexts=None, redo=None):
        """Translates the texts not yet in the translation memory and redoes the saved translations that are not good
        (see _to_redo; in 'redo' {text: reason} others to redo, if machine translations: e.g. the wrong lines of the
        XUnity cache), in groups, saving after each group. Returns how many texts are left without a translation.
        - Short texts already translated for other games come from the shared translation memory (see
          _shared_memory), except those whose context says "own": their meaning is only of this game (a key of the
          keyboard called "Escape").
        - Texts rejected by the checks are retried right away in another way (see _recover); those left
          without a translation go into problemi.json (see problems_path) and next time they are tried with
          new parameters.
        - The game names (profile["do_not_translate"]) stay as they are, like the codes."""
        redo_extra = redo
        unique = list(dict.fromkeys(texts))
        self._prepare_names(unique)
        self._current_backend = backend
        self.redone = 0
        self.last_failed = []
        self._succeeded = set()
        self._current_texts = unique  # for labels that are too long (see _shorten)
        self._too_long, self._from_shared, self._user_chose = {}, set(), False
        if trial.running():  # (it ends here: see trial.py)
            trial.translate(self, unique, backend, orig, dest, contexts)
        self._forget_without_codes(unique)
        from_shared, shared = 0, None
        own = {t for t, c in (contexts or {}).items() if c.get("own")}
        if not getattr(self, "test", False) and orig != language.AUTO:
            shared = self._shared_memory(orig, dest)
        else:
            self._read_machine()
        redo = self._to_redo(unique, dest, contexts, orig)
        if self.recovery and redo_extra:
            item_set = set(unique)
            for t, reason in redo_extra.items():
                if t in item_set and t not in redo and self.is_machine(t) and \
                        (self._problems.get(t) or {}).get("attempts", 0) < MAX_ATTEMPTS:
                    redo[t] = reason
        standard, changed = self.use_ready_words(unique, orig, dest, contexts, shared)
        ready = standard | changed
        for t in ready:
            redo.pop(t, None)
        self._current_texts = [t for t in unique if t not in standard]  # (the others are not asked shorter)
        own |= ready  # (alone, in another game, it can be another word)
        own |= {t for t in unique if self._in_glossary(t) or self._persons(t, orig) or self.typed_in(t)}
        # a translation of this game made by someone else, if there is one; the user's glossary comes first
        from . import shared_translation
        if shared_translation.take(self, unique, redo) and self.recovery and getattr(backend, "uses_context", False):
            redo.update({t: self._why_outside(self._outside_glossary(t)) for t in unique
                         if t not in redo and self._outside_glossary(t)})
        if shared is not None:
            pattern = protected_pattern(self._protected())
            problems_removed = False
            for t in unique:
                if (t in self.memory and t not in redo) or not _is_short(t) or t not in shared or t in own:
                    continue
                v = shared[t]
                if v == self.memory.get(t):
                    continue
                if not valid_shared_entry(t, v, dest, self._shared_origin.get(t), pattern):
                    self._shared_skipped.add(t)  # old entry that does not pass the checks: translated again
                    continue
                self.memory[t] = self._machine[t] = v
                ready.add(t)
                by_hand = (self._shared_origin.get(t) or {}).get("by_hand")
                (self._from_fixes if by_hand else self._from_shared).add(t)
                if t in redo:
                    del redo[t]
                    self.redone += 1
                problems_removed = self._problems.pop(t, None) is not None or problems_removed
                from_shared += 1
            if from_shared:
                self._save_memory()
            if problems_removed:
                self._save_problems()
        missing = [t for t in unique if t not in self.memory or t in redo]
        before = {t: self.memory.get(t) for t in redo}  # the translations to redo, as they were
        # the saved translation is already one round: redoing it with the same questions (seeds 42, 7, 11) would give
        # the same answer, so it starts from the new seeds
        self._min_round = {t: 1 for t in redo if t not in self._for_character}
        redo_contexts = contexts or {}
        contexts = self._with_fixes(missing, contexts)
        self.log("Game texts: %d, already translated: %d%s, to translate: %d" % (
            len(unique), len(unique) - len(missing),
            " (%d from other games)" % from_shared if from_shared else "", len(missing)))
        self.log(DETAIL + "  (%d characters to translate)" % sum(len(t) for t in missing))
        try:
            return self._translate_missing(missing, backend, orig, dest, contexts)
        except interruption.Interrupted as e:  # for who offers to write what is ready into the game
            e.new = sum(1 for t in missing if t in self.memory and self.memory[t] != before.get(t))
            e.translated, e.total = sum(1 for t in unique if t in self.memory), len(unique)
            raise
        finally:
            same_names.keep_better(self, {t: before[t] for t in redo if redo[t] == OTHER_NAME}, orig, dest, contexts)
            still = self._still_to_redo(redo, before, dest, redo_contexts)
            self.redone += sum(1 for t in redo if t in self._succeeded and t not in still
                                and self.memory.get(t) != before[t])
            if not getattr(self, "test", False):
                self._update_machine(missing)
            self._note_fast(missing)
            if shared is not None:
                self._update_shared(shared, orig, dest, [t for t in missing if t not in still and t not in own and
                                                         t not in self.same_names], before)
            self._update_problems(missing, redo, still)
            self._note_glossary(unique)
            self._note_character(missing, orig, ready)
            self._record_long()
            self._min_round = {}

    def _ready_words(self, texts, orig, dest, contexts=None):
        """{text: translation} of the words that alone say too little to a translator and have a ready translation: the
        words of every menu, "On" and "Off", the language menu, the words that RPG Maker puts in every game. Of these
        last ones, with contexts, only those that the game has among the words of RPG Maker."""
        words = menu_words.ready(texts, orig, dest, {*texts, *self.memory})
        people = {n for names in self._lines_of.values() for n in names} if words else ()
        for t, v in list(words.items()):  # not the name of something or someone (a dog called "Skip")
            context = (contexts or {}).get(t) or {}
            if context.get("own") or (context.get("key") or "").split(".")[-1] == "name" or t.strip() in people or \
                    lost_names(t, v, protected_pattern(self._protected(t))):
                del words[t]
        words.update(language.switches(texts, orig, dest))
        engine = self.profile.get("engine")
        if engine in ("rpgmaker", "tyrano"):  # (elsewhere the translation may be a new language of the game's menu,
            words.update(language.in_menu(texts, orig, dest))  # next to the original one)
        if engine == "rpgmaker":
            for t in texts:
                if contexts is None or (contexts.get(t) or {}).get("standard"):
                    v = rpgmaker_terms.translation(t, orig, dest)
                    if v is not None:
                        words[t] = v
        return words

    def use_ready_words(self, texts, orig, dest, contexts=None, shared=None, others=()):
        """The ready translations (_ready_words) and the texts that are a term of the user's glossary go into the
        translation memory, unless there is a fix made by hand there. What someone chose comes before a ready
        translation: the glossary, also for a term inside the text, a shared translation, and a fix made by hand in
        another game ('shared': the memory of all the games). others: more texts of the game, for the words that are
        recognized together ("On" and "Off"). Returns (the texts that now have the ready one, those whose translation
        changed)."""
        from . import shared_translation
        contexts, pattern = contexts or {}, protected_pattern(self._protected())
        terms = {t: v for t, v in ((t, self._glossary.exact(t)) for t in texts if self._glossary) if v is not None}
        words, wanted = self._ready_words(list(dict.fromkeys([*texts, *others])), orig, dest, contexts), set(texts)
        words = {t: v for t, v in words.items() if t in wanted}
        received = shared_translation.offered(self, words)
        for t, v in list(words.items()):
            origin, context = self._shared_origin.get(t) if shared and t in shared else None, contexts.get(t) or {}
            menu = not context.get("standard") and menu_words.translation(t, dest) == v
            if t in terms or t in received or self._glossary and (
                    self._glossary.broken(t, v)[0] or any(n in t and n not in v for n in self._glossary.kept)):
                del words[t]
            elif origin and origin.get("by_hand") and (menu or context.get("standard")) and \
                    valid_shared_entry(t, shared[t], dest, origin, pattern):
                words[t] = shared[t]
            elif menu and _weight(v) > label_space(t, (context.get("references") or {}).values(), context.get("space")):
                del words[t]  # (the translator can be asked for a shorter one)
        changed = {t: v for t, v in {**words, **terms}.items()
                   if self.memory.get(t) != v and (t not in self.memory or self.is_machine(t))}
        if changed:
            self._read_machine().update(changed)
            self.memory.update(changed)
            self._forget_fast(changed)
            self._save_memory()
            if not getattr(self, "test", False):
                self._update_machine(())
            if [t for t in changed if self._problems.pop(t, None) is not None]:
                self._save_problems()
        return {t for t, v in words.items() if self.memory.get(t) == v}, set(changed)

    def renew_ready_words(self, orig):
        """As use_ready_words, for all the translation memory: the games whose texts are also found while playing have
        there some that are not in their files. Returns the texts whose translation changed."""
        self._prepare_names()
        dest = self.profile["target_language"]
        shared = self._shared_memory(orig, dest) if not self.test and orig != language.AUTO else None
        return self.use_ready_words(list(self.memory), orig, dest, shared=shared)[1]

    def chosen_by_user(self, texts, orig, contexts=None):
        """The user chose the translations that these texts have now: where there is a ready one (_ready_words) they
        count as fixed by hand, otherwise it would win at the next translation."""
        words = self._ready_words(list(self.memory), orig, self.profile["target_language"], contexts)
        chosen = [t for t in texts if t in words and isinstance(self.memory.get(t), str) and self.memory[t] != words[t]]
        if chosen and not self.test:
            self._read_machine().update(dict.fromkeys(chosen, ""))
            self._update_machine(())

    def with_ready_words(self, orig):
        """The texts that already have their ready translation (see _ready_words): a translator would only make them
        worse."""
        words = self._ready_words(list(self.memory), orig, self.profile["target_language"])
        return {t for t, v in words.items() if self.memory[t] == v}

    def _in_glossary(self, text):
        """True if the user's glossary has a say on this text: its translation is only of this game."""
        return bool(self._glossary) and (self._glossary.exact(text) is not None or bool(self._glossary.found(text))
                                         or any(name in text for name in self._glossary.kept))

    def glossary_texts(self, instructions=True):
        """The texts of the translation memory whose machine translation does not respect the user's glossary (for the
        games whose texts are also found while playing, and are not in their files). instructions: False for a
        translator that does not follow the terms inside the sentences: only the texts that would change with it."""
        self._prepare_names()
        if not self._glossary:
            return []
        kept = protected_pattern(self._glossary.kept)
        output = []
        for t, v in self.memory.items():
            if isinstance(v, str) and self.is_machine(t):
                whole = self._glossary.exact(t)
                if v != whole if whole is not None else (
                        instructions and self._outside_glossary(t) or lost_names(t, v, kept)):
                    output.append(t)
        return output

    def linked_to(self, names):
        """The machine translations of the sentences that say one of these names, just fixed by hand, differently."""
        names = set(names)
        return [t for t in self.glossary_texts() if names.intersection(self._glossary.found(t))]

    def to_adapt(self, instructions=True):
        """The texts whose machine translation is not as the user wants them now: glossary and main character.
        instructions: as for glossary_texts."""
        return list(dict.fromkeys(self.glossary_texts(instructions) + (self.character_texts() if instructions else [])))

    def _still_to_redo(self, redo, before, dest, contexts):
        """{text: reasons} of the saved translations redone now that are still not good: equal to the previous one or
        not passing the current checks (entry_problems: the local translator checks less, for example not the
        language). They count as a failed attempt (problemi.json, 'memory'), so they are not redone at every run
        beyond MAX_ATTEMPTS. Those the game could not show are judged by apply()."""
        still = {}
        if not self.recovery or not redo:
            return still
        pattern = protected_pattern(self._protected())
        for t in redo:
            v = self.memory.get(t)
            if t not in self._succeeded or not isinstance(v, str) or \
                    (self._problems.get(t) or {}).get("where") == "game":
                continue
            references = ((contexts or {}).get(t) or {}).get("references") or {}
            reasons = entry_problems(t, v, dest, self.pattern_of(t, pattern), list(references.values()))
            if not reasons and v == before.get(t) and t not in self._for_character:
                reasons = ["the same as before"]
            if reasons:
                still[t] = reasons
        return still

    def _machine_path(self):
        return self.memory_path[:-len(".json")] + ".automatiche.json"

    def _shared_memory(self, orig, dest):
        """The shared translation memory of the short texts, updated with the fixes made by hand in this game: a short
        text whose translation in the translation memory differs from the machine translation was fixed with
        'Fix translations', and the fix also holds for the other games (except an entry fixed by hand in another
        game: the first fix stays). The machine translation stays in .automatiche.json: so it is always known
        which entries were fixed by hand (and they are not touched)."""
        shared = self._read_json(shared_path(orig, dest), {}, "shared memory file")
        self._machine = None  # read again: the translator started by the game writes it too
        self._read_machine()
        try:
            origin = legacy.upgrade_entries(shared_file.read_json(shared_origin_path(orig, dest)))
        except FileNotFoundError:
            origin = {}
        except (OSError, ValueError):  # damaged service file: start over (on save it goes to .illeggibile)
            origin = {}
        self._shared_origin = {k: v for k, v in origin.items() if isinstance(v, dict)} \
            if isinstance(origin, dict) else {}
        self._shared_skipped = set()
        # files also written by the other open programs (e.g. the translator started by a game): see shared_file
        self._shared_file = shared_file.MergingFile(shared_path(orig, dest), shared)
        self._source_file = shared_file.MergingFile(shared_origin_path(orig, dest), self._shared_origin)
        # (only if it is needed: while playing this is done at every sentence)
        changed, ready = 0, self._ready_words(list(self.memory), orig, dest) if "" in self._machine.values() else {}
        for t, v in self.memory.items():
            if not (isinstance(v, str) and v and _is_short(t)):
                continue
            auto = self._machine.get(t)
            if auto is None or v == auto:  # machine translation, or from before they were recorded: not a fix
                continue
            if self._persons(t, orig) or t in self._said_to or auto == "" and (self._in_glossary(t) or t in ready):
                continue  # (in another game the person can be another one, and the glossary too: see put_back; a
                # translation of the translator, chosen instead of a ready one, is not a fix: see chosen_by_user)
            if v.strip() == t.strip() or self.typed_in(t):  # left as it is (e.g. a name): holds only for this game
                continue
            already = self._shared_origin.get(t) or {}
            if shared.get(t) == v or (already.get("by_hand") and already.get("game") != self.profile.get("name")):
                continue
            shared[t] = v
            self._shared_origin[t] = {"by_hand": True, "game": self.profile.get("name"), "version": __version__}
            changed += 1
        if changed:
            self.log("  Shared memory: %d corrections made by hand in this game now apply to every game" % changed)
            self._shared_file.save(shared)
            self._save_origin()
        return shared

    def _save_origin(self):
        try:
            self._source_file.save(self._shared_origin)
        except OSError as e:
            self.log("  ! Shared memory origin not saved (%s)" % e)

    def _provenance(self):
        """Where a translation made now comes from: translator, model, PatchSmith version, game."""
        b = getattr(self, "_current_backend", None)
        b = getattr(b, "_backend", b)  # the real translator inside the wrapper of the live translator
        return {"backend": getattr(b, "name", None), "model": getattr(b, "model", None), "version": __version__,
                "game": self.profile.get("name")}

    def _update_machine(self, missing):
        """The machine translations just written (redone ones too) go into .automatiche.json."""
        machine = self._read_machine()
        for t in missing:
            if isinstance(self.memory.get(t), str):
                machine[t] = self.memory[t]
        try:
            self._machine_file.save(machine)
        except OSError as e:
            self.log("  ! Automatic translations not recorded (%s)" % e)

    def _forget_machine(self, texts):
        """These translations are about to change: until _update_machine writes them again it is not said who made them,
        so that one saved just before PatchSmith is closed does not look like a fix made by hand."""
        machine = {} if self.test else self._read_machine()
        if [t for t in texts if machine.pop(t, None) is not None]:
            self._update_machine(())

    def _update_shared(self, shared, orig, dest, missing, before=None):
        """The short texts translated now go into the shared translation memory, with their origin
        (shared_origin_path). Only those: the old entries of the game's translation memory may come from versions
        without today's checks. Not those left equal to the original (names), nor those that do not pass the current
        checks (entry_problems: an entry with its origin holds for all games without further checks). An entry of the
        shared memory is replaced only if it had been skipped because it did not pass the checks, or if it was this
        game's translation just redone ('before')."""
        before = before or {}
        origin = getattr(self, "_shared_origin", None)
        if origin is None:
            origin = self._shared_origin = {}
        skipped_texts = getattr(self, "_shared_skipped", set())
        provenance = self._provenance()
        pattern = protected_pattern(self._protected())
        new_items = 0
        for t in missing:
            v = self.memory.get(t)
            if not (isinstance(v, str) and v.strip() and _is_short(t) and v.strip() != t.strip()) or v == before.get(t):
                continue
            if t in shared and t not in skipped_texts and shared[t] != before.get(t):
                continue
            if entry_problems(t, v, dest, pattern):
                continue
            shared[t] = v
            origin[t] = dict(provenance)
            new_items += 1
        if not new_items:
            return
        try:
            self._shared_file.save(shared)
        except OSError as e:
            self.log("  ! Shared memory not updated (%s)" % e)
            return
        if hasattr(self, "_source_file"):
            self._save_origin()

    def _update_problems(self, missing, redo, still=None):
        """problemi.json after a translation: the translated texts leave the list (those that could not be written
        to the game stay until apply() manages to write them); those left without a translation enter it,
        with the reason and the passes made (next time the local translator uses new seeds). A saved translation
        to redo that did not succeed stays the previous one, noted; a redone one that is still not good
        ('still', see _still_to_redo) stays noted with the passes made."""
        if not self.recovery:
            return
        still = still or {}
        failed = set(self.last_failed)
        steps = getattr(self, "_steps", 1)
        has_changed = False
        for t in missing:
            entry = self._problems.get(t)
            # passes already made: those noted, and at least one for a saved translation to redo (see _rounds)
            handled = max((entry or {}).get("attempts", 0), getattr(self, "_min_round", {}).get(t, 0)) + steps
            if t in self._succeeded:
                if entry and entry.get("where") == "game":  # the new translation is judged by apply()
                    self._mark_problem(t, attempts=handled)
                    has_changed = True
                elif t in still:
                    self._mark_problem(t, reason="%s; redone, but still not right (%s)" % (
                        redo.get(t) or "suspicious saved translation", ", ".join(still[t])), where="memory",
                        attempts=handled, value=self.memory.get(t))
                    has_changed = True
                elif entry:
                    del self._problems[t]
                    has_changed = True
                continue
            if t not in failed:  # not attempted (translator stopped or paused): stays as it was
                continue
            if t in redo and entry and entry.get("where") == "game":
                self._mark_problem(t, attempts=handled)
            elif t in redo:
                self._mark_problem(t, reason="%s; redoing it failed, the previous one stays" % redo[t],
                                     where="memory", attempts=handled, value=self.memory.get(t))
            else:
                self._mark_problem(t, reason=self._failure_reasons.get(t) or "no valid translation",
                                     where="translation", attempts=handled)
            has_changed = True
        if has_changed:
            self._save_problems()

    # --- labels too long for their space ------------------------------------------------------------------------

    def _long_labels(self, contexts=None, backend=None):
        """{text: space} of the short labels of this translation (short_label) whose translation is longer than
        their space (label_space): only machine translations (now too), not the fixes made by hand,
        and not those already noted with this same translation (problemi.json, 'length'): asked shorter once,
        or noted with an online translator and now again with an online one. Those noted with an online translator
        and now with the local one (backend.uses_context) are asked shorter, once."""
        if not self.recovery or getattr(self, "test", False):
            return {}
        local = getattr(backend, "asks_shorter", getattr(backend, "uses_context", False))
        output = {}
        succeeded = getattr(self, "_succeeded", set())
        for t in getattr(self, "_current_texts", ()):
            v = self.memory.get(t)
            if not isinstance(v, str) or not v.strip() or not short_label(t) or _unchanged(t, v):
                continue
            if t not in succeeded and not self.is_machine(t):
                continue  # fixed by hand, or from a version that did not record the machine translations
            problem = self._problems.get(t) or {}
            if problem.get("where") == "length" and problem.get("value") == v and \
                    (problem.get("requested", True) or not local):
                continue  # already asked shorter once (or already noted, and the translator cannot shorten it)
            if problem.get("where") in ("game", "memory"):
                continue  # the other checks redo it
            context = (contexts or {}).get(t) or {}
            space = label_space(t, (context.get("references") or {}).values(), context.get("space"))
            if _weight(v) > space + 0.01:
                output[t] = space
        return output

    def _shorten(self, backend, orig, dest, contexts=None):
        """The short labels too long for their space (e.g. 'Credits' -> 'Riconoscimenti'): with the local translator
        they are asked again once, with the maximum number of characters (context 'width'), and the shortest
        translation that passes the checks stays. Those still too long, and with the other translators (which do not
        know about a maximum space) all of them, go into problemi.json ('length', with the original text as key):
        they are shown in "Fix translations", list "Too long"."""
        try:
            self._ask_shorter(backend, orig, dest, contexts)
        except Exception as e:  # noqa: BLE001 - it is an extra: the translation just made stays valid and is written
            self.log("  ! shorter labels failed (%s: %s)" % (type(e).__name__, e))

    def _ask_shorter(self, backend, orig, dest, contexts=None):
        if self.translation_outcome is not None:  # translator blocked: next time
            return
        long_labels = self._long_labels(contexts, backend)
        if not long_labels:
            return
        if not getattr(backend, "asks_shorter", getattr(backend, "uses_context", False)):
            for t, space in long_labels.items():
                self._too_long[t] = (space, self.memory[t], False)
            self.log("  %d short labels are longer than the space they usually have (e.g. %r -> %r): you can see them "
                     "in 'Fix translations' ('Too long' list); the local translator can make them shorter" % (
                         len(long_labels), next(iter(long_labels))[:30], self.memory[next(iter(long_labels))][:40]))
            return
        if hasattr(backend, "pause") and backend.pause():
            return
        self.log("  %d short labels are longer than the space they usually have: asking for shorter ones"
                 % len(long_labels))
        pattern = protected_pattern(self._protected())
        shortened, followers = [], series.asked_once(self, long_labels)
        for group in _groups([t for t in long_labels if t not in followers],
                             getattr(backend, "max_texts", TEXTS_PER_GROUP)):
            interruption.check()
            protected = {t: protect(t, self._protected(t)) for t in group}
            requests = []
            for t in group:
                c = (contexts or {}).get(t) or {}
                requests.append({"key": c.get("key"), "references": c.get("references") or {},
                                  "do_not_use": c.get("do_not_use"), "width": max(1, int(long_labels[t])),
                                  "glossary": self._glossary.found(t),
                                  **main_character.context(self._persons(t, orig))})
            try:
                responses = backend.translate_lines([protected[t][0] for t in group], orig, dest, contexts=requests)
            except BackendError as e:  # the others are asked next time
                self.log("  ! shorter labels not requested: %s" % e)
                break
            except Exception as e:  # noqa: BLE001 - it is an extra: the previous translations stay
                self.log("  ! shorter labels failed (%s: %s)" % (type(e).__name__, e))
                break
            answers = dict(zip(group, responses))
            for t in [*group, *(n for n in followers if followers[n] in answers)]:
                old_folder = self.memory[t]
                if t in followers:
                    new_value = series.like(self, followers[t], self.memory[followers[t]], t, dest)
                else:
                    new_value = restore_placeholders(answers[t], protected[t][1], protected[t][0]) \
                        if answers[t] else None
                    new_value = capitalize_like(t, new_value, dest, protected[t][1]) if new_value else None
                references = list((((contexts or {}).get(t) or {}).get("references") or {}).values())
                if new_value and new_value.strip() and not _unchanged(t, new_value) \
                        and _weight(new_value) < _weight(old_folder) \
                        and not self._broken(t, new_value)[0] \
                        and not entry_problems(t, new_value, dest, self.pattern_of(t, pattern), references):
                    self.memory[t] = new_value
                    shortened.append(t)
                # still too long: it stays noted (the shorter one too); if it fits, it leaves the list
                still = _weight(self.memory[t]) > long_labels[t] + 0.01
                self._too_long[t] = (long_labels[t], self.memory[t], True) if still else None
            self._save_memory()
        if shortened:
            self._update_machine(shortened)
            self.shortened += len(shortened)
        still_long = sum(1 for v in self._too_long.values() if v)
        self.log("  Labels: %d shortened%s" % (len(shortened), ", %d still longer than usual (you can see them in "
                                                                   "'Fix translations', 'Too long' list)" % still_long
                                                    if still_long else ""))

    def _record_long(self):
        """The labels still too long go into problemi.json ('length'), with the space and the translation; those
        that fit now leave the list."""
        long_labels = getattr(self, "_too_long", None)
        if not long_labels or not self.recovery:
            return
        for t, data in long_labels.items():
            if data is None:
                if (self._problems.get(t) or {}).get("where") == "length":
                    del self._problems[t]
                continue
            space, value_, requested = data
            if (self._problems.get(t) or {}).get("where") not in (None, "length"):
                continue  # a more important problem (not translated, unfit for the game)
            # requested: already asked shorter to the local translator (if not, it is asked with that one:
            # _long_labels)
            self._mark_problem(t, reason="%d characters, usually about %d fit" % (
                round(_weight(value_)), int(space)), where="length", value=value_, space=int(space),
                requested=requested)
            self.long_noted += 1
        self._save_problems()
        self._too_long = {}

    def _by_person(self, texts, orig):
        """The texts, separated by for whom the translator is asked for them (see _persons): a line said by two
        characters is asked for each of them."""
        output = {}
        for t in texts:
            output.setdefault(self._asked_for(t, orig), []).append(t)
        return list(output.values())

    def _asked_for(self, text, orig):
        """_persons, or None if the translator accepts no instructions."""
        return self._persons(text, orig) if getattr(
            getattr(self, "_current_backend", None), "uses_context", False) else None

    def _start_person(self, text, orig):
        """The next lines are for whom this text is for: they do not use those translated for someone else."""
        self._person = self._asked_for(text, orig)
        self._cores_ok = self._cores_of.setdefault(self._person, {})

    def _translate_missing(self, missing, backend, orig, dest, contexts=None):
        self._cores_ok, self._steps, self._seen_rejects, self._failure_reasons = {}, 1, {}, {}
        self._person, self._cores_of, self._only_words = None, {}, set()
        if not missing:
            # (only the saved translations: the translator is started if needed)
            self._align_series(orig, dest, contexts)
            used = bool(self._long_labels(contexts, backend))
            try:
                if used:
                    self._shorten(backend, orig, dest, contexts)
                used = self._same_everywhere(backend, orig, dest, contexts) or used
                if used:
                    self._align_series(orig, dest, contexts, names_checked=True)
            except BaseException:
                used = True
                raise
            finally:
                if used and hasattr(backend, "close"):
                    backend.close()
            return 0
        pause = backend.pause() if hasattr(backend, "pause") else None
        if pause:  # service paused because of a previous block: no requests, so as not to extend it
            self.log("  ! Translation not started: %s" % pause)
            self.translation_outcome, self.translation_reason = "TRANSLATOR_BLOCKED", pause
            return len(missing)
        if hasattr(backend, "confirm"):  # it costs the user money: first the amount, then the question
            try:
                backend.confirm(self.profile.get("name"), missing)
            except Declined as e:
                if not (self.received or {}).get("covered"):
                    raise
                # the user said no to the cost, not to the shared translation: the other texts stay as they are
                self.log("  ! Translation not started: %s" % e)
                self.translation_outcome, self.translation_reason = "TRANSLATOR_BLOCKED", str(e)
                return len(missing)
        groups = [g for texts in self._by_person(missing, orig) for g in _groups(
            texts, min(TEXTS_PER_GROUP, getattr(backend, "max_texts", TEXTS_PER_GROUP)),
            getattr(backend, "max_chars", None))]
        # in the order of the game, not one person after the other: after "Stop" its first part is ready for everyone
        place = {t: i for i, t in enumerate(missing)}
        groups.sort(key=lambda g: place[g[0]])
        missing = [t for g in groups for t in g]
        if hasattr(backend, "estimate"):
            from .limiter import NAMES, describe_duration
            requests = backend.requests(missing) if hasattr(backend, "requests") else \
                [sum(len(t) + 1 for t in g) for g in groups]
            if getattr(backend, "limited", True):
                self.log("  Expected requests: about %d, estimated time: %s (PatchSmith goes slowly on purpose with "
                         "%s, to reduce the risk of being blocked)" % (len(requests),
                                                             describe_duration(backend.estimate(requests)),
                                                             NAMES.get(backend.name, backend.name)))
            else:
                self.log("  Local translator: %d texts, estimated time approximately %s. Do not start the game while "
                         "translating (the graphics card is busy)." % (len(requests),
                                                             describe_duration(backend.estimate(requests))))
            if hasattr(backend, "quota") and sum(requests) > backend.quota():
                self.log("  ! About %d characters are needed, more than the %d per day of %s: part of them gets "
                         "translated today, the rest on the following days (it resumes from where it stopped)."
                         % (sum(requests), backend.quota(), NAMES.get(backend.name, backend.name)))
        # the rejected proposals of the local translator say why a text did not pass (for problemi.json); in the
        # live translator it prepares them itself (xunity_service)
        own_rejects = self.recovery and getattr(backend, "rejects", False) is None
        if own_rejects:
            backend.rejects = {}
        try:
            if self.recovery and self._counted:  # (not in the live translator)
                progress.start(missing)
            try:
                failed, not_attempted = self._translate_groups(backend, groups, missing, orig, dest, contexts)
            finally:  # also with Stop or an error: what comes next has no count
                progress.finish()
                if self.recovery and self._counted and hasattr(backend, "remember_pace"):
                    backend.remember_pace()  # (not in the live translator: the game keeps the graphics card busy)
            if failed and self.recovery and self.translation_outcome is None:
                failed = self._recover(backend, failed, orig, dest, contexts)
            if failed and self.recovery:
                self._seen_rejects.update(getattr(backend, "rejects", None) or {})
                self._failure_reasons = self._reasons(failed, orig)
            self._align_series(orig, dest, contexts)
            self._shorten(backend, orig, dest, contexts)  # before closing the local translator
            self._same_everywhere(backend, orig, dest, contexts)
            self._align_series(orig, dest, contexts, names_checked=True)
        finally:
            if hasattr(backend, "close"):  # local translator: frees the graphics card and closes the server
                backend.close()
            if own_rejects:
                backend.rejects = None
        self.last_failed = failed
        total = len(failed) + not_attempted
        if not trial.running():
            self.log(DETAIL + "Memory: %d entries (%s)%s" % (
                len(self.memory), self.memory_path, ", untranslated: %d" % total if total else ""))
        return total

    def _same_everywhere(self, backend, orig, dest, contexts=None):
        """The names of the game said in the same way in all the texts (see same_names.settle); then the words alone
        said as the sentences do, which by now do not change any more (see single_words.settle); at the end
        the characters who say "tu" and not "vous" (see familiar.settle)."""
        try:
            asked = same_names.settle(self, backend, orig, dest, contexts)
            asked = single_words.settle(self, backend, orig, dest, contexts) or asked
            return familiar.settle(self, backend, orig, dest) or asked
        except Exception as e:  # noqa: BLE001 - it is an extra: the translations just made stay valid
            self.log("  ! names of the game not checked (%s: %s)" % (type(e).__name__, e))
            return True

    def _align_series(self, orig, dest, contexts=None, names_checked=False):
        """The numbered series said with the same words (see series.align): before the labels too long are asked
        shorter and the names of the game are checked, and after, because those redo some texts."""
        try:
            series.align(self, orig, dest, names_checked, contexts)
        except Exception as e:  # noqa: BLE001 - as in _same_everywhere
            self.log("  ! names of the game not checked (%s: %s)" % (type(e).__name__, e))

    def _translate_groups(self, backend, groups, missing, orig, dest, contexts=None):
        """([texts attempted and left without a valid translation], how many were not attempted because the translator
        stopped or the group was skipped because of an error)."""
        failed, not_attempted = [], 0
        handled = 0
        for group in groups:
            start = handled
            handled += len(group)
            self.log(DETAIL + "  texts %d-%d of %d" % (start + 1, start + len(group), len(missing)))
            if progress.current():
                progress.current().group(group)
            # in the window the progress every 10% (not every group of texts)
            if start and len(groups) > 2 and start * 10 // len(missing) > (start - len(group)) * 10 // len(missing):
                self.log("  Translated %d of %d (%d%%)..." % (start, len(missing), start * 100 // len(missing)))
            try:
                interruption.check()
                if start and hasattr(backend, "confirm"):  # (asks only if the lines asked twice were too many)
                    backend.confirm(self.profile.get("name"), missing[start:])
                self._start_person(group[0], orig)
                failed += self._translate_group(backend, group, orig, dest, contexts)
            except interruption.Interrupted:
                self.log("  Stopped: the translations done so far are saved (%d in memory) and next time it resumes "
                         "from there." % len(self.memory))
                raise
            except BackendError as e:  # service unreachable or blocked: resumes at the next run
                self.log("  ! translation interrupted: %s" % e)
                self.translation_outcome, self.translation_reason = "TRANSLATOR_BLOCKED", str(e)
                self.last_error = e
                not_attempted += len(missing) - start
                break
            except Exception as e:  # problem with this group: skip it and continue with the next ones
                self.log("  ! group skipped (%s: %s)" % (type(e).__name__, e))
                self.last_error = e
                not_attempted += len(group)
            finally:
                self._save_memory()
        return failed, not_attempted

    def _rounds(self, split_parts):
        """{line: passes already made} from the attempts noted in problemi.json for the texts the line comes from (at
        least one for a saved translation to redo: see translate_texts)."""
        rounds = {}
        if not self.recovery:
            return rounds
        minimum = getattr(self, "_min_round", {})
        for t, parts in split_parts.items():
            g = max((self._problems.get(t) or {}).get("attempts", 0), minimum.get(t, 0))
            if g:
                for _, n, _ in parts:
                    if n:
                        rounds[n] = max(rounds.get(n, 0), g)
        return rounds

    def _translate_group(self, backend, group, orig, dest, contexts=None, step=0, alone=False):
        """Translates a group of texts line by line, with the game's codes and names protected, and saves in the
        translation memory those with all lines translated; returns the others. step: the rounds already made in this
        translation (0 = the first; after that only the missing lines are asked, with new seeds: see _recover). alone:
        each line is asked, also those of a numbered series (see series.ready)."""
        split_parts = {t: split_lines(t) for t in group}
        cores_ok = getattr(self, "_cores_ok", {})
        cores = list(dict.fromkeys(n for parts in split_parts.values() for _, n, _ in parts
                                    if _to_translate(n) and not (step and n in cores_ok)))
        protected = {n: protect(n, self._protected(n)) for n in cores}
        # a line made only of the game's codes and names ('Cup Dog Games') stays as it is, without asking for it
        unchanged = {n: n for n in cores if protected[n][1] and not _to_translate(_TOKEN.sub("", protected[n][0]))}
        terms = getattr(self, "_glossary", None)  # a line that is a term of the user's glossary: its translation
        # the names of the game to say as they are elsewhere: in the live translator all the saved ones, from the start
        same = getattr(self, "_same", None) or {}
        if not same and not getattr(self, "recovery", True):
            same = same_names.while_playing(self, orig)
        unchanged.update({n: same[n] for n in cores if n in same})
        unchanged.update({n: v for n, v in ((n, terms.exact(n)) for n in cores if terms) if v is not None})
        again = {n for t, parts in split_parts.items() if t in getattr(self, "_min_round", {}) for _, n, _ in parts}
        done, waiting = ({}, {}) if alone else series.ready(
            self, [n for n in cores if n not in unchanged and n not in again], dest, contexts)
        unchanged.update(done)
        to_ask = [n for n in cores if n not in unchanged and n not in waiting]
        extra = {}
        if (contexts or terms or same or self._someone_known()) and getattr(backend, "uses_context", False):
            extra["contexts"] = _core_contexts(split_parts, to_ask, contexts or {})
            if terms:
                extra["contexts"] = terms.contexts([protected[n][0] for n in to_ask], extra["contexts"])
            if same:
                for i, n in enumerate(to_ask):
                    names = same_names.found(same_names.visible(protected[n][0]), same, same_names.is_english(orig))
                    if names:
                        c = extra["contexts"][i] or {}
                        extra["contexts"][i] = dict(c, glossary={**names, **(c.get("glossary") or {})})
            if self._person:
                ready = self._ready_for_character(split_parts, protected, orig)
                extra["contexts"] = [dict(c or {}, **main_character.context(self._person), **ready.get(n, {}))
                                     for n, c in zip(to_ask, extra["contexts"])]
        rounds = {}
        if getattr(backend, "varying_seeds", False) and getattr(self, "recovery", True):
            already = self._rounds(split_parts)
            rounds = {n: already.get(n, 0) + step for n in to_ask}
            if any(rounds.values()):
                extra["rounds"] = [rounds[n] for n in to_ask]
        try:
            translated_items = backend.translate_lines([protected[n][0] for n in to_ask],
                                                       orig, dest, **extra) if to_ask else []
        except BaseException as e:  # block, quota used up or "Stop" halfway: what arrived is saved
            partials = getattr(e, "partials", None)
            if partials and len(partials) == len(to_ask):
                mapping, _ = self._mapping(to_ask, protected, partials, dest)
                mapping.update(unchanged)
                self._in_memory(split_parts, mapping)
            raise
        mapping, to_fall_back = self._mapping(to_ask, protected, translated_items, dest)
        mapping.update(unchanged)
        if to_fall_back:  # the pieces between the placeholders of the whole group, in a single request
            try:
                fallback = self._translate_in_pieces(backend, to_fall_back, orig, dest,
                                                rounds={n: rounds.get(n, 0) for n in to_fall_back} if rounds else None)
            except BaseException:  # Stop or block during the fallback: the group's already good translations stay
                self._in_memory(split_parts, mapping)
                raise
            for n, restored_text in fallback.items():
                if restored_text:
                    mapping[n] = capitalize_like(n, restored_text, dest, protected[n][1])
        self.last_group = {"split": split_parts, "protected": protected, "mapping": mapping,
                           "fallen_back": to_fall_back}
        mapping.update(series.follow(self, waiting, mapping, dest))
        failed = self._in_memory(split_parts, mapping)
        asked = {t for t in failed if any(n in waiting and n not in mapping for _, n, _ in split_parts[t])}
        if not asked:
            return failed
        return [t for t in failed if t not in asked] + self._translate_group(
            backend, [t for t in failed if t in asked], orig, dest, contexts, step, alone=True)

    @staticmethod
    def _mapping(cores, protected, translated_items, dest):
        """({core: valid translation}, [cores with damaged placeholders to re-translate in pieces])."""
        mapping, to_fall_back = {}, []
        for n, t in zip(cores, translated_items):
            restored_text = restore_placeholders(t, protected[n][1], protected[n][0]) if t else None
            if restored_text is None and protected[n][1] and t:
                to_fall_back.append(n)
            elif restored_text:
                mapping[n] = capitalize_like(n, restored_text, dest, protected[n][1])
        return mapping, to_fall_back

    def _in_memory(self, split_parts, mapping):
        """Saves in the translation memory the texts with all lines translated (also in a group or round before this
        one, in the same translation). Returns the texts left without a translation."""
        if not hasattr(self, "_cores_ok"):
            self._cores_ok = {}
        self._cores_ok.update(mapping)
        series.note(self, mapping)
        succeeded = getattr(self, "_succeeded", None)
        failed = []
        for text, parts in split_parts.items():
            if all(n in self._cores_ok or not _to_translate(n) for _, n, _ in parts):
                translated = reassemble_lines(parts, self._cores_ok)
                if not plurals.same(text, translated):  # (a plural written on more lines: each was translated alone)
                    failed.append(text)
                    continue
                self.memory[text] = translated
                (self._for_someone.add if getattr(self, "_person", None) else self._for_someone.discard)(text)
                if succeeded is not None:
                    succeeded.add(text)
            else:
                failed.append(text)
        return failed

    def _recover(self, backend, failed, orig, dest, contexts=None):
        """New automatic rounds, right away, for the texts rejected by the checks (before, the same question was
        repeated with the same parameters, and the answer was the same at every run):
        1. the missing lines split into sentences and into the pieces between the codes, each translated on its own, in
           a single request; the local translator uses new seeds, derived from the text and the round;
        2. the model stays the chosen one: the texts still rejected go into problemi.json ('Fix translations').
        Returns the texts still without a translation."""
        self.log("  %d texts rejected by the checks: retrying them right away in a different way (separate phrases, "
                 "different parameters)" % len(failed))
        self._steps = 2
        remaining, stopped = [], False
        for texts in self._by_person(failed, orig):
            self._start_person(texts[0], orig)
            split_parts = {t: split_lines(t) for t in texts}
            rounds = self._rounds(split_parts)
            lines = list(dict.fromkeys(n for parts in split_parts.values() for _, n, _ in parts
                                       if _to_translate(n) and n not in self._cores_ok))
            fallback = {}
            try:
                if not stopped:
                    fallback = self._translate_in_pieces(backend, lines, orig, dest, sentences=True,
                                                         rounds={n: rounds.get(n, 0) + 1 for n in lines})
            except BackendError as e:  # translator stopped or blocked: resumes at the next run
                self.log("  ! new pass interrupted: %s" % e)
                self.translation_outcome, self.translation_reason, self.last_error = "TRANSLATOR_BLOCKED", str(e), e
                stopped = True
            except Exception as e:  # noqa: BLE001 - the new rounds are an extra: the translations made are written
                self.log("  ! new pass failed (%s: %s)" % (type(e).__name__, e))
                self.last_error = e
            self._cores_ok.update({n: capitalize_like(n, r, dest, protect(n, self._protected(n))[1])
                                   for n, r in fallback.items() if r})
            remaining += self._in_memory(split_parts, {})
            self._save_memory()
        # no automatic model switch: the one chosen by the user is used (the Quality model instead of the Fast
        # one would take minutes and the graphics card without being asked); the remaining ones can be re-translated
        # with the Quality model from 'Fix translations', if wanted
        recovered = len(failed) - len(remaining)
        self.log("  More passes: %d texts translated, %d still untranslated" % (recovered, len(remaining)))
        return remaining

    def _reasons(self, failed, orig):
        """{text: why it was left without a translation} for problemi.json, from the rejected proposals of the local
        translator (the checks they did not pass)."""
        output = {}
        for t in failed:
            reasons = []
            self._start_person(t, orig)
            for _, n, _ in split_lines(t):
                if not n or not _to_translate(n) or n in self._cores_ok:
                    continue
                proposal = self._seen_rejects.get(protect(n, self._protected(n))[0])
                if proposal:
                    reasons += [m for m in proposal[1] if m not in reasons]
            output[t] = ("rejected by the checks (%s)" % ", ".join(reasons)) if reasons else \
                "the translator didn't provide a valid translation"
        return output

    def _translate_in_pieces(self, backend, cores, orig, dest, sentences=False, rounds=None):
        """Fallback: translates separately the pieces of text between the placeholders (sentences=True: also each
        sentence on its own), of all the cores together with a single call to the translator. rounds: {core: round} for
        the seeds of the local translator. Returns {core: translation or None}."""
        prepared, unique_pieces, piece_round = {}, [], {}
        code = re.compile(r"\[\[\d+\]\]")
        for core in cores:
            text, placeholders = protect(core, self._protected(core))
            pieces = re.split(r"(\[\[\d+\]\])", text)
            if sentences:  # also between one sentence and the next (the spaces between sentences stay as they are)
                pieces = [x for p in pieces for x in
                         ([p] if code.fullmatch(p) else re.split(r"((?<=[.!?…。！？])\s+)", p))]
            prepared[core] = (pieces, placeholders)
            for p in pieces:
                if p.strip() and not code.fullmatch(p) and _to_translate(p):
                    unique_pieces.append(p.strip())
                    piece_round[p.strip()] = max(piece_round.get(p.strip(), 0), (rounds or {}).get(core, 0))
        unique_pieces = list(dict.fromkeys(unique_pieces))
        extra = {}
        if rounds and getattr(backend, "varying_seeds", False) and any(piece_round.values()):
            extra["rounds"] = [piece_round[p] for p in unique_pieces]
        terms = getattr(self, "_glossary", None)
        person = main_character.context(self._person)
        if (terms or person) and getattr(backend, "uses_context", False):
            extra["contexts"] = [dict(c or {}, **person) or None for c in (
                terms.contexts(unique_pieces) if terms else [None] * len(unique_pieces))]
        translated_items = dict(zip(unique_pieces, backend.translate_lines(unique_pieces, orig, dest, **extra))) \
            if unique_pieces else {}
        output = {}
        for core, (pieces, placeholders) in prepared.items():
            to_translate = [p for p in pieces if p.strip() and not code.fullmatch(p) and _to_translate(p)]
            if any(not translated_items.get(p.strip()) for p in to_translate):
                output[core] = None
                continue
            reassembled = "".join(
                (p[:len(p) - len(p.lstrip())] + translated_items[p.strip()] + p[len(p.rstrip()):])
                if p in to_translate else p
                for p in pieces
            )
            output[core] = restore_placeholders(reassembled, placeholders)
        return output

    def apply(self):
        """Writes the translations in the translation memory to the game's files (does not use the network). The account
        stays in self.last_apply: texts translated (ok) and left untranslated (missing), the first originals left
        (examples), translations rejected because the game would not show them well, files written, game open, files
        that could not be written (blocked: [(file, why)]; their translations stay saved).
        The rejected translations go into problemi.json with the reason (see _record_applied)."""
        trial.keep_out(self.profile["game_folder"])
        self.last_apply = {"ok": 0, "missing": 0, "examples": [], "discarded": 0, "writes": 0, "is_open": False,
                           "blocked": []}
        self._refused, self._applied = {}, set()
        if (self.profile.get("engine") in ("gamemaker", "rpgmaker", "tyrano") or archive.containers(self.profile)) and \
                game_open(self.profile["game_folder"]):
            self.log("  ! The game is open: close it and try again (it rereads some texts only when restarted).")
            self.last_apply["is_open"] = True
            return False
        total_ok = total_missing = 0
        self._left_as_is = 0  # labels left like the original on purpose (as the game does in its translations)
        self._examples, self._rejected, self._writes = {}, 0, 0
        in_archive = {}  # {archive: [texts translated in its files, files written]}
        for entry in self.profile["file"]:
            written_before = self._writes
            try:
                if entry.get("format", "json") == "web-ui":
                    ok, missing = self._apply_webui(entry)
                elif entry.get("format") == "lines":
                    ok, missing = self._apply_lines(entry)
                elif entry.get("format") == "csv":
                    ok, missing = self._apply_csv(entry)
                elif entry.get("format") in ("unity-tables", "unity-assets"):
                    ok, missing = self._apply_unity_tables(entry)
                elif entry.get("format") == "rpgmaker":
                    ok, missing = self._apply_rpgmaker(entry)
                elif entry.get("format") == "gamemaker-code":
                    ok, missing = self._apply_gamemaker_code(entry)
                elif entry.get("format") == "tyrano":
                    ok, missing = self._apply_tyrano(entry)
                else:
                    ok, missing = self._apply_json(entry)
            except OSError as e:  # in use, protected, disk full: the player is told which file and why
                self.log("  ! %s skipped: %s" % (entry["path"], e))
                self.last_apply["blocked"].append((entry["path"], e))
                ok, missing = 0, 0
            except (ValueError, UnicodeDecodeError) as e:
                self.log("  ! %s skipped: %s" % (entry["path"], e))
                ok, missing = 0, 1
            total_ok += ok
            total_missing += missing
            if archive.split(entry["path"]):
                count = in_archive.setdefault(archive.split(entry["path"])[0], [0, 0])
                count[0] += ok
                count[1] += self._writes - written_before
        lost, blocked = self._write_archives(in_archive)
        total_ok, total_missing = total_ok - lost - blocked, total_missing + lost
        self.log("Applied: %d texts translated%s, %d still untranslated." % (
            total_ok, ", %d left untranslated, as in the game's translations" % self._left_as_is
            if self._left_as_is else "", total_missing))
        self.last_apply.update(ok=total_ok, missing=total_missing, examples=list(self._examples),
                                   discarded=self._rejected, writes=self._writes)
        self._record_applied()
        return total_missing == 0 and not self.last_apply["blocked"]

    def _write_archives(self, in_archive):
        """Packed games: puts the translated files, so far only in the temporary folder, into their archive. Returns
        how many texts are not in the game because the archive does not allow it, and because it could not be
        written (last_apply["blocked"])."""
        lost = blocked = 0
        for container, (translated, files) in in_archive.items():
            names = [archive.split(e["path"])[1] for e in self.profile["file"]
                     if (archive.split(e["path"]) or ("",))[0] == container]
            try:
                refusal = archive.refusal(self.profile["game_folder"], container)
                if refusal:  # (a protection that came with an update of the game, after the translation)
                    raise ValueError(refusal)
                if archive.workspace(self.profile["game_folder"], container).commit(names, self.log):
                    self.log("  %s: written again, with the translated files" % container)
            except (OSError, ValueError) as e:
                self.log("  ! %s skipped: %s" % (container, e))
                if isinstance(e, OSError):
                    self.last_apply["blocked"].append((container, e))
                    blocked += translated
                else:
                    lost += translated
                self._writes, self._applied = self._writes - files, set()  # (nothing leaves the list of the problems)
        return lost, blocked

    def _refuse(self, text, reason, entry, do_not_use="", width=None):
        """A saved translation that cannot be written to the game (the original stays): noted for problemi.json.
        width: the characters that fit, if it is too long."""
        if isinstance(text, str) and text not in self._refused:
            self._refused[text] = {"reason": reason, "file": entry.get("path"), "width": width,
                                     "do_not_use": "".join(dict.fromkeys(do_not_use or ""))}

    def _record_applied(self):
        """After apply(): the rejected translations go into problemi.json (where 'game', with the reason and the
        characters not to use); the machine translations will be redone at the next translation with the right
        instruction (see _to_redo), those fixed by hand stay (they are shown in 'Show remaining'). The texts written
        to the game leave the list, except the suspect saved translations ('memory'): they can be written, but stay
        noted (with the passes made, which stop them after MAX_ATTEMPTS) as long as that translation is in the
        translation memory."""
        if not self.recovery:
            return
        has_changed = False
        for t in self._applied:
            entry = self._problems.get(t)
            if entry is None or t in self._refused:
                continue
            if entry.get("where") in ("memory", "length") and entry.get("value") == self.memory.get(t):
                continue  # (suspect and too long: they are written, but stay noted until they change)
            del self._problems[t]
            has_changed = True
        machine = 0
        for t, info in self._refused.items():
            before = self._problems.get(t) or {}
            is_machine = self.is_machine(t)
            machine += is_machine and not self._letters_settled(self.memory[t], info, self._charges())
            self._mark_problem(t, reason=info["reason"], where="game", file=info.get("file"),
                                 value=self.memory.get(t), is_machine=is_machine,
                                 do_not_use="".join(dict.fromkeys((before.get("do_not_use") or "")
                                                                  + info["do_not_use"]))
                                 or None, width=info.get("width"),
                                 attempts=max(before.get("attempts", 0), 1))  # redone: new seeds
            has_changed = True
        if machine and not self._lacks_alphabet(self.profile["target_language"]):
            self.log("  %d automatic translations can't be written to the game: I'll redo them with the right "
                     "instruction at the next translation" % machine)
        if has_changed:
            self._save_problems()

    def _remaining(self, texts):
        """Notes the first originals left without a translation (to show them to the user)."""
        for t in texts:
            if len(self._examples) >= 20:
                return
            if isinstance(t, str) and t.strip():
                self._examples[t] = True

    def _apply_json(self, entry):
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        special = entry.get("line_break") or entry.get("bullet")
        originals = 0  # labels left like the original on purpose (they are not missing translations)
        left_alone = set()  # their positions
        if special or self._game_fonts():
            raw_texts = dict(self._raw_json(f.data, entry))
            replacements, adapted, rejected, too_wide = {}, 0, [], []
            limits = entry.get("limits") or {}
            undrawable = []
            for p, t in units:
                translated = self.memory.get(t)
                if not translated:
                    continue
                # lowercase game (sprite font): holds for the texts written in lowercase; those with normal
                # capitals (system messages) the game draws with another font
                lowercase = entry.get("capitals") == "lowercase" and not adapter_gamemaker._mixed_words(
                    adapter_gamemaker._without_placeholders(raw_texts[p]))
                if lowercase:  # the game writes in lowercase: capitals would be icons or missing letters
                    translated = adapter_gamemaker.to_lowercase(translated, raw_texts[p], entry.get("codes", []),
                                                              self.profile["target_language"])
                limit = limits.get(adapter_gamemaker.key_of(p)) if isinstance(p, tuple) and p else None
                if special:  # again with the game's line breaks and symbols, and in the space the game gives the text
                    reassembled = adapter_gamemaker.reassemble_line_breaks(
                        raw_texts[p], translated, entry.get("line_break"), entry.get("bullet"),
                        limit[0] if limit else None, limit[1] if limit else None)
                    if reassembled is None:
                        rejected.append(p)
                        # the game's signs (line break, symbol) written inside the translation: not next time
                        markers = "".join(s for s in (entry.get("line_break") or "", entry.get("bullet") or "")
                                        if s and not s.isalnum() and s in translated)
                        self._refuse(t, "different format from the original (different paragraphs or the game's line "
                                        "break character within the sentence)", entry, markers)
                        continue
                    translated = reassembled
                if limit and entry.get("line_break"):
                    line_len = adapter_gamemaker._longest_line(translated, entry["line_break"])
                    short = len(raw_texts[p].split()) <= 2 and entry["line_break"] not in raw_texts[p]
                    if line_len > 1.25 * limit[0] and short and len(limit) > 2 and limit[2] >= 2:
                        originals += 1  # like the official translations that leave it as it is (e.g. 'vsync:')
                        left_alone.add(p)
                        continue
                    if line_len > max(limit[0] + 2, 1.1 * limit[0]):
                        too_wide.append((" ".join(t.split())[:30], line_len, limit[0]))
                is_ready = self._adapt(translated, raw_texts[p], repair=False, lowercase=lowercase)
                if is_ready is None:
                    undrawable.append(translated)
                    absent = self._missing_chars(translated, raw_texts[p], lowercase)
                    self._refuse(t, "characters that the game's fonts can't draw: %s" % " ".join(absent),
                                   entry, absent)
                    continue
                adapted += is_ready != translated
                replacements[p] = is_ready
            if adapted:
                self.log("  %s: %d texts adapted to the game's font characters" % (entry["path"], adapted))
            if originals:
                self.log("  %s: %d short labels left untranslated, as in the game's official translations (the "
                         "translation didn't fit)" % (entry["path"], originals))
            if undrawable:
                self.log("  ! %s: %d translations have characters the game's fonts can't draw and stay untranslated, "
                         "e.g. %r (I'll redo the ones written by PatchSmith without those characters; the ones fixed "
                         "by hand need correcting with 'Fix translations')"
                         % (entry["path"], len(undrawable), undrawable[0][:60]))
            if too_wide:
                too_wide.sort(key=lambda x: x[2] - x[1])
                self.log("  ! %s: %d texts might not fit their space (longer than every version in the game), e.g. %s: "
                         "if needed, shorten them with 'Fix translations' ('Too long' list)" % (
                             entry["path"], len(too_wide),
                             ", ".join("'%s' %d/%d characters" % x for x in too_wide[:4])))
            if rejected:
                self.log("  ! %s: %d translations left untranslated because they don't have the shape of the original "
                         "text (different paragraphs or a '%s' typed by hand), e.g. %s (I'll redo the ones written by "
                         "PatchSmith; the ones fixed by hand need correcting with 'Fix translations')"
                         % (entry["path"], len(rejected), entry.get("line_break") or "*",
                            ", ".join(str(p[-1]) for p in rejected[:3])))
            self._rejected += len(rejected) + len(undrawable)
        else:
            replacements = {p: self.plain(self.memory[t]) for p, t in units if t in self.memory}
        missing = len(units) - len(replacements) - originals
        if entry.get("ink"):  # with what each string of the story has around its text
            replacements = {p: adapter_ink.put_back(adapter_webjson.at_path(f.data, p), t, replacements[p])
                            for p, t in units if p in replacements}
        new_items = adapter_webjson.apply(f.data, replacements)
        problems = adapter_webjson.verify_structure(f.data, new_items, set(replacements))
        if problems:
            self.log("  ! %s NOT written, structure check failed: %s" % (entry["path"], problems[:3]))
            self._remaining(t for _, t in units)
            return 0, len(units)
        self._remaining(t for p, t in units if p not in replacements and p not in left_alone)
        data_bytes = f.serialize(new_items)  # raises ValueError if the JSON cannot be represented
        adapter_webjson.reread_strict(data_bytes, f.lenient)
        path = self._game_path(entry["path"])
        if entry.get("new_language"):  # one more language in the game: the original file stays as it is
            new = self._prepare_new_language(path, entry["new_language"], entry, data_bytes)
            adapter_webjson.write_atomic(new, data_bytes)
            self._writes += 1
            self._applied.update(t for p, t in units if p in replacements)
            self.log("  %s: %d texts translated, %d still untranslated (language added to the game; %s stays original)"
                     % (entry["new_language"], len(replacements), missing, entry["path"]))
            self._left_as_is += originals
            return len(replacements), missing
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for p, t in units if p in replacements)
        self.log("  %s: %d texts translated, %d still untranslated" % (entry["path"], len(replacements), missing))
        self._left_as_is += originals
        return len(replacements), missing

    def _prepare_new_language(self, source, relative, entry, data_bytes):
        """Before writing the added language (e.g. local/italian.json):
        - the file of the original language goes back to the original if a previous version had translated it in place
          (even if it had then been fixed by hand: the fixed version is set aside, .patchsmith-modificato);
        - a file with that name that does not belong to PatchSmith (e.g. a translation made by others) is not touched;
        - an added language fixed by hand is set aside before rewriting it;
        - the added language is recorded (with the fingerprint of what is written) among the files created in the info
          of the original file's backup, so 'Restore originals' removes it."""
        new = self._game_path(relative)
        if os.path.normcase(os.path.dirname(new)) != os.path.normcase(os.path.dirname(source)):
            raise ValueError("the new language file must be placed next to the original file")
        name = os.path.basename(new)
        backup = source + BACKUP_SUFFIX
        info = read_info(source) if os.path.exists(backup) else None
        if os.path.exists(new) and (info is None or name not in info.get("created", [])):
            raise ValueError("%s already exists and wasn't created by PatchSmith (someone else's translation?): I "
                             "won't touch it. Move or rename it if you want PatchSmith's translation" % relative)
        if info is None:
            info = create_backup(source, {"created_only": True})
        else:
            current = _hash_file(source)
            if current != info["original_hash"] and (current in info.get("written_hashes", [])
                                                      or self._looks_translated(source, entry)):
                if current not in info.get("written_hashes", []):
                    shutil.copyfile(source, source + ".patchsmith-modificato")
                    self.log("  ! %s was translated and fixed by hand: the fixed version is kept in %s"
                             % (os.path.basename(source), os.path.basename(source) + ".patchsmith-modificato"))
                with open(backup, "rb") as f:
                    adapter_webjson.write_atomic(source, f.read())
                if _hash_file(source) != info["original_hash"]:
                    raise RuntimeError("I can't restore the original of %s" % source)
                self.log("  %s: Restored to original (the translation is now a separate language)"
                         % os.path.basename(source))
            info["created_only"] = True
        expected = (info.get("created_hashes") or {}).get(name)
        if os.path.exists(new) and expected and _hash_file(new) != expected and not self._looks_translated(new, entry):
            # it is no longer ours (e.g. an official italian.json arrived with an update): it is not touched
            info["created"] = [c for c in info.get("created", []) if c != name]
            info["created_hashes"] = {k: v for k, v in (info.get("created_hashes") or {}).items() if k != name}
            save_info(source, info)
            raise ValueError("%s has been replaced by a file that isn't from PatchSmith (is this a game update?): I "
                             "won't touch it. If the game now has its own translation, choose it from the menu"
                             % relative)
        if os.path.exists(new) and expected and _hash_file(new) != expected:
            shutil.copyfile(new, new + ".patchsmith-modificato")
            self.log("  ! %s had been fixed by hand: rewriting it, the fixed version is kept in %s (to fix a "
                     "translation, use 'Fix translations')" % (name, name + ".patchsmith-modificato"))
        if name not in info.get("created", []):
            info["created"] = info.get("created", []) + [name]
        info["created_hashes"] = dict(info.get("created_hashes") or {}, **{name: _hash_bytes(data_bytes)})
        info["patchsmith_version"] = __version__
        save_info(source, info)  # before writing, and also to move to the new name of the info file
        return new

    def _game_fonts(self):
        """'gamemaker' or 'xna' if the translations must be adapted to the characters of the game's fonts (in GameMaker
        a character the font lacks becomes a small square, in XNA it can make the game close), otherwise None.
        Also holds for the game profiles of the generic search, with the engine detected in profile["game_engine"]."""
        if self.profile.get("engine") == "gamemaker":
            return "gamemaker"
        return self.profile.get("game_engine") if self.profile.get("game_engine") in ("gamemaker", "xna") else None

    def _adapt(self, translated, original, repair=True, lowercase=False):
        """Translation with only the characters the game's fonts can draw (None: impossible). 'repair':
        also the rules of the codes between slashes of line-based files (e.g. /name/ in Dokimon). 'lowercase': text of
        a game that writes in lowercase with a sprite font (Forager): the characters of that font apply."""
        font = self._game_fonts()
        gamemaker = font == "gamemaker"
        if not hasattr(self, "_allowed"):
            self._allowed = None
            if gamemaker:
                self._allowed = adapter_gamemaker.font_chars(self.profile["game_folder"], self.log,
                                                                 self.profile.get("official_letters"),
                                                                 self.profile.get("file_language"))
                if self._allowed is None:
                    self.log("  ! I'm having trouble finding the game's fonts (data.win): for safety, I'm only using "
                             "ASCII characters")
                    self._allowed = set(ASCII)
            elif font == "xna":  # None if the game has no XNB fonts: no limit
                self._allowed = adapter_xna.font_chars(self.profile["game_folder"], self.log)
        is_ready = translated = self.plain(translated)
        allowed = self._allowed
        if lowercase and gamemaker:
            if not hasattr(self, "_allowed_sprite"):
                mapping = adapter_gamemaker.sprite_font_chars(self.profile["game_folder"])
                self._allowed_sprite = set(mapping) | {" ", "*", "\n"} if mapping else None
            allowed = self._allowed_sprite or allowed
        if allowed is not None:
            is_ready = adapt_chars(translated, allowed | set(original), self.profile["target_language"])
        if is_ready is not None and gamemaker and repair:
            is_ready = adapter_gamemaker.repair(original, is_ready)
        return is_ready

    def plain(self, translated):
        """A translation without the letters that the game doesn't have, when the player, or the game, said which they
        are (profile["missing_chars"], see symptoms.py): è -> e'."""
        excluded = self.profile.get("missing_chars")
        if not excluded or not isinstance(translated, str):
            return translated
        return adapt_without(translated, excluded, self.profile["target_language"], partly=True) or translated

    def for_game(self):
        """The saved translations, as they go into the game (see plain)."""
        return {t: self.plain(v) for t, v in self.memory.items()} if self.profile.get("missing_chars") else self.memory

    def _missing_chars(self, translated, original, lowercase=False):
        """The characters of the translation the game's fonts cannot draw, not even adapted (see _adapt)."""
        return "".join(c for c in dict.fromkeys(translated)
                       if not c.isspace() and self._adapt(c, original, repair=False, lowercase=lowercase) is None)

    MAX_TABLE_REJECTS = 5  # translations removed one at a time until the bundle read back matches

    def _remove_crc(self, entry):
        """Unity Localization with the Addressables catalog (catalog.json) that checks the fingerprint (CRC) of the
        bundles: before rewriting a bundle, the CRC of this game profile's bundles (only those) is set to 0 in the
        catalog. The catalog has its backup and its info like the other files: 'Restore originals' puts it
        back; if a game update changes it, the new one becomes the original. If the bundle is not found
        in the catalog it stops (ValueError): the bundle is not written."""
        rel = entry["catalog"]
        catalog = self._game_path(rel)
        source = self._original(catalog)
        if source is None:
            raise ValueError("I can't find the bundle catalog (%s)" % rel)
        names = [os.path.basename(v["path"]) for v in self.profile.get("file", [])
                if v.get("catalog") == rel and v.get("path")]
        with open(source, "rb") as f:
            original = f.read()
        new = adapter_unity_loc.remove_crc(original, names)
        if new is None:
            raise ValueError("I can't remove the checksum (CRC) check of %s from the game's catalog: not modifying it"
                             % ", ".join(names))
        with open(catalog, "rb") as f:
            current = f.read()
        if current != new:
            self._prepare_write(catalog, new)
            adapter_webjson.write_atomic(catalog, new)
            self.log(DETAIL + "  %s: removed the CRC check of %s" % (os.path.basename(catalog),
                                                                            ", ".join(names)))

    def _tmp_chars(self, entry):
        """The characters the game's TextMeshPro fonts can draw (font_unity), or None if unknown (no
        limit), or if XUnity is in the game too and draws the missing letters with a font of Windows
        (adapter_unity.fallback_font). Read once per translation; the result stays in memory/<game>.unity/font.json
        until the game's files change."""
        if self.profile.get("engine") == "unity" and self.profile.get("fallback_font"):
            return None
        if not hasattr(self, "_allowed_tmp"):
            self._allowed_tmp = None
            data = font_unity.bundle_data(self.profile["game_folder"], entry["path"])
            if data and os.path.isdir(data):
                cache = data_folder("memory", "%s.unity" % self.profile["name"], "font.json")
                try:
                    self._allowed_tmp, reason = font_unity.allowed_chars(data, self.log, cache=cache)
                except Exception as e:  # noqa: BLE001 - the fonts are an extra check: an odd file must not
                    # stop the writing of the translations (it goes on without limits, as before)
                    self._allowed_tmp, reason = None, "%s: %s" % (type(e).__name__, e)
                dest = self.profile["target_language"]
                if self._allowed_tmp is None:
                    self.log("  Game fonts: I don't know which characters they have (%s), not limiting them" % reason)
                else:
                    absent_letters = [c for c in typical_letters(dest) if c not in self._allowed_tmp]
                    self.log(DETAIL + "  Game fonts: %s%s" % (reason, "; they don't have %s: adapting them (e.g. "
                                                                          "e')"
                                                                  % " ".join(absent_letters) if absent_letters else ""))
        return self._allowed_tmp

    def _apply_unity_tables(self, entry):
        """Rewrites the bundle of the text tables (or the game's file with its own tables, see adapter_unity_assets:
        the same steps) with the translations, first checking that, read back, it has the
        same texts in the same order. A translation without letters would disappear from the table read back: the
        original stays. If the check fails because of another translation, that one is removed (up to
        MAX_TABLE_REJECTS); the removed ones go into problemi.json. The characters no TextMeshPro font of the game can
        draw are adapted (chars.adapt_chars: è -> e'); a translation that cannot be adapted stays untranslated
        and goes into problemi.json (the next translation redoes it without those characters)."""
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        allowed = self._tmp_chars(entry)
        # characters the game said it cannot draw (Unity log, see checks.py)
        excluded = set(self.profile.get("missing_chars") or "")
        dest = self.profile["target_language"]
        replacements, adapted, font_rejected = {}, [], 0
        for pos, t in units:
            v = self.memory.get(t)
            if not isinstance(v, str):
                continue
            if not any(c.isalpha() for c in v):
                self._refuse(t, "translation without letters: it can't be written in the text table", entry)
                continue
            if not plurals.same(t, v):
                self._refuse(t, "the forms of a plural are not those of the original", entry)
                continue
            is_ready, absent = _adapt_tmp(v, t, allowed, excluded, dest)
            if is_ready is None:
                self._refuse(t, "characters that the game's fonts can't draw: %s" % " ".join(absent),
                               entry, absent)
                font_rejected += 1
                continue
            if is_ready != v:
                adapted.append((v, is_ready))
            replacements[pos] = is_ready
        if adapted:
            self.log("  %s: %d texts adapted to the characters of the game's fonts (e.g. %r -> %r)" % (
                os.path.basename(entry["path"]), len(adapted), adapted[0][0][:40], adapted[0][1][:40]))
            self._font_adapted = getattr(self, "_font_adapted", 0) + len(adapted)
        if font_rejected:
            self.log("  ! %s: %d translations have characters the game's fonts can't draw and stay untranslated (I'll "
                     "redo the ones written by PatchSmith without those characters; the ones fixed by hand need "
                     "correcting with 'Fix translations')" % (os.path.basename(entry["path"]),
                                                                     font_rejected))
        for _ in range(self.MAX_TABLE_REJECTS + 1):
            data_bytes = f.serialize(replacements)
            expected_list = [replacements.get(pos, t) for pos, t in units]
            reread_texts = f.reread(data_bytes)
            if expected_list == reread_texts:
                break
            # the first entry that does not match: if it is a translation it is removed and it tries again
            differs = next((i for i, (a, r) in enumerate(zip(expected_list, reread_texts)) if a != r),
                           min(len(expected_list), len(reread_texts)))
            pos, text = units[differs] if differs < len(units) else (None, None)
            if pos not in replacements:
                data_bytes = None
                break
            del replacements[pos]
            self._refuse(text, "the text table doesn't match this translation", entry)
        else:
            data_bytes = None
        if data_bytes is None:
            self.log("  ! %s NOT written: the check after rewriting doesn't match" % entry["path"])
            self._remaining(t for _, t in units)
            return 0, len(units)
        path = self._game_path(entry["path"])
        if entry.get("catalog"):  # the catalog first: a rewritten bundle with the CRC still there would not load
            self._remove_crc(entry)
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in replacements)
        self._rejected += len({t for t in self._refused if self._refused[t].get("file") == entry["path"]})
        self._remaining(t for pos, t in units if pos not in replacements)
        missing = len(units) - len(replacements)
        self.log("  %s: %d texts translated, %d still untranslated" % (os.path.basename(entry["path"]),
                                                                       len(replacements), missing))
        return len(replacements), missing

    def _rpgmaker_font(self):
        """(ruler, characters) of the game's font: the ruler measures the lines (adapter_rpgmaker.Ruler), the
        characters are None if they are not known (no limit). Read once."""
        if not hasattr(self, "_rpgmaker_ruler"):
            settings = self.profile.get("rpgmaker") or adapter_rpgmaker.default_settings()
            font = settings.get("font")  # in the game's folder; the older versions also name one of Windows
            font = font if not font or os.path.isabs(font) else self._game_path(font)
            widths = adapter_rpgmaker.font_widths(font) if font else None
            chars, dest = set(widths) if widths else None, self.profile["target_language"]
            absent = [c for c in typical_letters(dest) if widths and c not in widths]
            if settings.get("version", "MV") in adapter_rpgmaker.BROWSER and \
                    lacks_letters(chars, dict({"": "".join(absent)}, **self.memory), dest):
                chars = None
                self.log(DETAIL + "  Game font (%s): it lacks letters without a replacement, the game draws them with "
                                  "a Windows font" % os.path.basename(settings["font"]))
            elif absent:
                self.log(DETAIL + "  Game font (%s): it doesn't have %s, adapting them (e.g. e')" % (
                    os.path.basename(settings["font"]), " ".join(absent)))
            self._rpgmaker_ruler = adapter_rpgmaker.Ruler(settings, widths), chars
        return self._rpgmaker_ruler

    def _apply_rpgmaker(self, entry):
        """Data file of RPG Maker (adapter_rpgmaker, adapter_rgss): only the player's texts are rewritten; the messages
        are wrapped again to the lines of the game, so they may take more or fewer commands. The letters the game's font
        lacks are adapted; if one cannot be, in MV and MZ all of them are written as they are, because the engine (a
        browser) draws them with a Windows font, in the older versions the text stays untranslated. So does a
        description that does not fit in its window."""
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        ruler, chars = self._rpgmaker_font()
        dest = self.profile["target_language"]
        replacements, adapted, long = {}, 0, []
        done, rejected = set(), set()
        for pos, text in units:
            translated = self.memory.get(text)
            if not isinstance(translated, str) or not translated.strip():
                continue
            if translated.count("\n") != text.count("\n"):
                rejected.add(text)
                self._refuse(text, "different lines from the original (%d instead of %d)" % (
                    translated.count("\n") + 1, text.count("\n") + 1), entry)
                continue
            if translated == text:  # e.g. only a name: the lines stay as the game has them
                done.add(pos)
                continue
            is_ready = adapt_chars(self.plain(translated), Filter(chars, added=text), dest) if chars else \
                self.plain(translated)
            if is_ready is None and f.settings.get("version", "MV") in adapter_rpgmaker.BROWSER:
                is_ready = translated
            if is_ready is None:
                absent = undrawable(translated, Filter(chars, added=text), dest)
                rejected.add(text)
                self._refuse(text, "characters that the game's fonts can't draw: %s" % " ".join(absent), entry, absent)
                continue
            arranged = f.arrange(pos, is_ready, ruler)
            if arranged is None:
                rejected.add(text)
                width = f.room(pos, ruler)  # (None: it is not its length)
                long += [text] if width else []
                self._refuse(text, f.refusal, entry, width=width)
                continue
            adapted += is_ready != translated
            replacements[pos] = arranged
            done.add(pos)
        long = list(dict.fromkeys(long))
        if len(long) == 1:
            self.log("  ! %s: a description is too long for the game's window and stays in the original: %r (you can "
                     "shorten it with 'Fix translations')" % (entry["path"], long[0][:60]))
        elif long:
            self.log("  ! %s: %d descriptions are too long for the game's window and stay in the original, e.g. %r "
                     "(you can shorten them with 'Fix translations')" % (entry["path"], len(long), long[0][:60]))
        self._rejected += len(rejected)
        data_bytes = f.serialize(replacements)  # RpgMakerError (ValueError) if the file read back differs: not written
        missing = len(units) - len(done)
        self._remaining(t for pos, t in units if pos not in done)
        path = self._game_path(entry["path"])
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in done)
        self.log(DETAIL + "  %s: %d texts translated, %d still untranslated%s" % (
            entry["path"], len(done), missing, ", %d adapted to the font characters" % adapted if adapted else ""))
        return len(done), missing

    def _apply_tyrano(self, entry):
        """Scenario file of TyranoScript (adapter_tyrano). The letters the game's font lacks are drawn by the engine (a
        browser) with another one: nothing to adapt. A file that cannot be written again goes back to the original, and
        the outcome says it: the rest of the story goes on."""
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        replacements = {pos: self.plain(self.memory[text]) for pos, text in units
                        if isinstance(self.memory.get(text), str) and self.memory[text].strip()}
        originals = dict(units)
        path = self._game_path(entry["path"])
        try:
            data_bytes, rejected = f.serialize({pos: t for pos, t in replacements.items() if t != originals[pos]},
                                               self.profile["target_language"])
        except Exception as e:  # noqa: BLE001 - whatever it is, it must not leave the game translated halfway
            self.log("  ! %s skipped: %s" % (entry["path"], str(e) if isinstance(e, ValueError) else repr(e)))
            self.profile["texts_left_in"] = "files"
            units, replacements, rejected = [], {}, {}
            with open(self._original(path, entry=entry), "rb") as source:
                data_bytes = source.read()
        for pos, reason in rejected.items():
            del replacements[pos]
            self._refuse(originals[pos], reason, entry)
        self._rejected += len(rejected)
        missing = len(units) - len(replacements)
        self._remaining(t for pos, t in units if pos not in replacements)
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in replacements)
        self.log(DETAIL + "  %s: %d texts translated, %d still untranslated" % (
            entry["path"], len(replacements), missing))
        return len(replacements), missing

    def _apply_lines(self, entry):
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        replacements, adapted = {}, 0
        for pos, text in units:
            translated = self.memory.get(text)
            if not translated:
                continue
            if translated.count("\n") != text.count("\n"):
                self._rejected += 1  # different number of lines (e.g. badly fixed by hand)
                self._refuse(text, "different lines from the original (%d instead of %d)" % (
                    translated.count("\n") + 1, text.count("\n") + 1), entry)
                continue
            is_ready = self._adapt(translated, text)
            if is_ready is None:
                self._rejected += 1
                absent = self._missing_chars(translated, text)
                self._refuse(text, "characters that the game's fonts can't draw: %s" % " ".join(absent),
                               entry, absent)
                continue
            adapted += is_ready != translated
            replacements[pos] = is_ready
        # each translation that would change how the game reads the file stays untranslated (on its own)
        data_bytes, rejected = f.serialize_robust(replacements)
        for pos in rejected:
            del replacements[pos]
        if rejected:
            originals = dict(units)
            self.log("  ! %s: %d translations left untranslated because the game would read them incorrectly (e.g. %r)"
                     % (entry["path"], len(rejected), originals.get(rejected[0], "")[:60]))
            self._rejected += len(rejected)
            for pos in rejected:
                self._refuse(originals.get(pos), "the game would misinterpret the file with this translation (an empty "
                                                 "line, a number, or a file marker where the text should go)", entry)
        missing = len(units) - len(replacements)
        self._remaining(t for pos, t in units if pos not in replacements)
        path = self._game_path(entry["path"])
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in replacements)
        self.log("  %s: %d texts translated, %d still untranslated%s" % (
            entry["path"], len(replacements), missing,
            ", %d adapted to the font characters" % adapted if adapted else ""))
        return len(replacements), missing

    def _apply_gamemaker_code(self, entry):
        """The texts written in the code of a GameMaker game (gamemaker_code): the translations go at the end of
        data.win, or of the game's program (gamemaker_native: only if the user agreed, see automatic._ask_program). A
        translation with other lines, without one of the signs the game's code looks for, or with characters the fonts
        cannot draw stays untranslated."""
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        if entry.get("data_file"):
            from . import configurator
            problems = configurator.executable_checks()
            if problems or not configurator.has_consent(self.profile["game_folder"]):
                self.log("  ! %s skipped: %s" % (entry["path"], problems[0] if problems else NO_CONSENT))
                self._remaining(t for _, t in units)
                return 0, len(units)
        replacements, adapted, rejected = {}, 0, set()
        for pos, text in units:
            translated = self.memory.get(text)
            if not isinstance(translated, str) or not translated.strip():
                continue
            if translated.count("\n") != text.count("\n"):
                rejected.add(text)
                self._refuse(text, "different lines from the original (%d instead of %d)" % (
                    translated.count("\n") + 1, text.count("\n") + 1), entry)
                continue
            is_ready = self._adapt(translated, text, repair=False)
            if is_ready is None:
                rejected.add(text)
                absent = self._missing_chars(translated, text)
                self._refuse(text, "characters that the game's fonts can't draw: %s" % " ".join(absent),
                               entry, absent)
                continue
            written, signs = f.ready(pos, is_ready)
            if written is None:
                rejected.add(text)
                self._refuse(text, "the signs that the game's code looks for in this text are not the same: %s"
                             % " ".join(signs), entry)
                continue
            adapted += is_ready != translated
            replacements[pos] = written
        if rejected:
            self.log("  ! %s: %d translations can't be written to the game and stay in the original, e.g. %r"
                     % (entry["path"], len(rejected), min(rejected)[:60]))
        self._rejected += len(rejected)
        data_bytes = f.serialize(replacements)  # GameMakerError (ValueError) if it does not read back: not written
        missing = len(units) - len(replacements)
        self._remaining(t for pos, t in units if pos not in replacements)
        path = self._game_path(entry["path"])
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in replacements)
        self.log("  %s: %d texts translated, %d still untranslated%s" % (
            entry["path"], len(replacements), missing,
            ", %d adapted to the font characters" % adapted if adapted else ""))
        return len(replacements), missing

    def _apply_csv(self, entry):
        """CSV table with one column per language (adapter_csv): only the cells of the original column are rewritten.
        The separator and the quotes in a file that the game splits by hand are replaced (CSVFile.adapt); a
        translation with a different number of lines, or with characters the fonts cannot draw, stays
        untranslated."""
        f, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        replacements, adapted, rejected = {}, 0, []
        for pos, text in units:
            translated = self.memory.get(text)
            if not translated:
                continue
            if translated.count("\n") != text.count("\n"):
                rejected.append(text)
                self._refuse(text, "different lines from the original (%d instead of %d)" % (
                    translated.count("\n") + 1, text.count("\n") + 1), entry)
                continue
            is_ready = self._adapt(translated, text, repair=False)
            if is_ready is None:
                rejected.append(text)
                absent = self._missing_chars(translated, text)
                self._refuse(text, "characters that the game's fonts can't draw: %s" % " ".join(absent),
                               entry, absent)
                continue
            is_ready = f.adapt(is_ready)  # e.g. ',' -> ';' in a table that the game splits on commas
            forbidden = f.unwritable(is_ready)
            if forbidden:
                rejected.append(text)
                self._refuse(text, "characters that the game's table does not allow in the text: %s" % " ".join(
                    repr(c) if c.isspace() else c for c in forbidden), entry,
                    forbidden.replace("\n", "").replace("\r", ""))
                continue
            adapted += is_ready != translated
            replacements[pos] = is_ready
        if rejected:
            self.log("  ! %s: %d translations left untranslated because the game wouldn't read them correctly, e.g. %r "
                     "(I'll redo the ones written by PatchSmith; the ones fixed by hand need correcting with 'Fix "
                     "translations')" % (entry["path"], len(rejected), rejected[0][:60]))
            self._rejected += len(rejected)
        data_bytes = f.serialize(replacements)  # CSVError (ValueError) if the file read back differs: not written
        missing = len(units) - len(replacements)
        self._remaining(t for pos, t in units if pos not in replacements)
        path = self._game_path(entry["path"])
        self._prepare_write(path, data_bytes)
        adapter_webjson.write_atomic(path, data_bytes)
        self._writes += 1
        self._applied.update(t for pos, t in units if pos in replacements)
        self.log("  %s: %d texts translated, %d still untranslated%s" % (
            entry["path"], len(replacements), missing,
            ", %d adapted to the font characters" % adapted if adapted else ""))
        return len(replacements), missing

    def _apply_webui(self, entry):
        index = self._game_path(entry["path"])
        _, units = self._load(entry)
        if units is None:
            self.log("  %s: This file no longer exists in the game, so I'm skipping it" % entry["path"])
            return 0, 0
        dictionary = {t: self.plain(self.memory[t]) for _, t in units if t in self.memory}
        if "texts" in entry:  # "Fine" of the original may also be the Italian for "End", which the game's files now
            # have: on the screen nobody can tell which one it is, and the word stays as it is
            written = {adapter_webui.normalize(line) for t, v in self.for_game().items()
                       if v != t and isinstance(v, str) for line in [v] + v.split("\n")}
            both = {t for t, v in dictionary.items() if v != t and adapter_webui.normalize(t) in written}
            if both:
                self.log("  %s: %d texts stay as they are on the screen, because they are also the translation of "
                         "another text (e.g. %r)" % (entry["path"], len(both), min(both)[:60]))
                units = [(pos, t) for pos, t in units if t not in both]
                dictionary = {t: v for t, v in dictionary.items() if t not in both}
        missing = len(units) - len(dictionary)
        self._remaining(t for _, t in units if t not in dictionary)

        with open(self._original(index), "rb") as f:
            html, encoding = adapter_webui.decode_html(f.read())
        new_html = adapter_webui.insert_tag(html)
        if new_html.count(adapter_webui.SCRIPT_NAME) != 1:
            self.log("  ! %s: Tag insertion failed, interface NOT modified" % entry["path"])
            return 0, len(units)
        html_bytes = adapter_webui.encode_html(new_html, encoding)
        others = [(t, v) for t, v in self.for_game().items() if t not in dictionary and isinstance(v, str)]
        script_bytes = adapter_webui.generate_script(
            dictionary, adapter_webui.made_with_construct(os.path.dirname(index)),
            self.profile.get("engine") == "rpgmaker",
            web_texts.inside_translations(dictionary, others)).encode("utf-8")
        script = os.path.join(os.path.dirname(index), adapter_webui.SCRIPT_NAME)

        # 1) backup and record (fingerprint and created file) before any writing
        info = self._prepare_write(index, html_bytes)
        if adapter_webui.SCRIPT_NAME not in info.get("created", []):
            info["created"] = info.get("created", []) + [adapter_webui.SCRIPT_NAME]
            save_info(index, info)
        # 2) script, checked before hooking it to the page
        adapter_webjson.write_atomic(script, script_bytes)
        syntax = adapter_webui.check_script(script)
        if syntax is False:
            self.log("  ! %s: The generated script is invalid; interface NOT modified" % entry["path"])
            return 0, len(units)
        # 3) page with the tag
        adapter_webjson.write_atomic(index, html_bytes)
        self._writes += 1
        self._applied.update(dictionary)
        self.log("  %s: interface, %d texts translated, %d still untranslated%s" % (
            entry["path"], len(dictionary), missing,
            "" if syntax else " (script syntax not verified: Node.js not present)"))
        return len(dictionary), missing

    def restore(self):
        """Puts back the originals of ALL the changed files in the game's folder."""
        paths = find_info(self.profile["game_folder"])
        if not paths:
            self.log("  No files modified: the game is already in its original state.")
            return False
        for path in paths:
            restore_file(path, self.log)
        return True

    def show_status(self, examples=8):
        unique = {}
        for entry in self.profile["file"]:
            _, units = self._load(entry, update=False)
            if units is None:
                self.log("  %s: It no longer exists in the game" % entry["path"])
                continue
            for _, t in units:
                unique[t] = t in self.memory
            packed = archive.split(entry["path"])
            is_modified = os.path.exists((os.path.join(self.profile["game_folder"], *packed[0].split("/")) if packed
                                          else self._game_path(entry["path"])) + BACKUP_SUFFIX)
            kinds = {"web-ui": "interface", "lines": "texts", "csv": "text table", "gamemaker-code": "texts",
                     "tyrano": "texts"}
            kind = kinds.get(entry.get("format"), "data")
            self.log("  %s (%s): %d texts, %s" % (entry["path"], kind, len(units),
                                                 "translated (backup available)" if is_modified else "original"))
        translated_items = sum(unique.values())
        self.log("Unique texts: %d, translated in memory: %d, missing: %d" % (len(unique), translated_items,
                                                                              len(unique) - translated_items))
        for t in [t for t, ok in unique.items() if ok][:examples]:
            self.log("  EN: %s\n  %s: %s" % (t[:160].replace("\n", " / "), self.profile["target_language"].upper(),
                                              self.memory[t][:160].replace("\n", " / ")))
