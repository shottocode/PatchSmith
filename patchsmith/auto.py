"""Automatic procedure: from the game folder to the applied translation, with no manual steps.

Used by the graphical interface and by the `tn auto` command.
"""
import collections
import datetime
import errno
import glob
import json
import os
import re
import shutil
import struct

from . import (adapter_gamemaker, adapter_unity, adapter_unreal, adapter_xna, font_unity, gamemaker, language,
               official_language, unity_texts)
from . import (adapter_csv, adapter_gettext, adapter_godot, adapter_lines, adapter_renpy, adapter_rgss,
               adapter_rpgmaker, adapter_tyrano, adapter_unity_assets, adapter_unity_loc, adapter_web_live,
               adapter_webjson, adapter_webui, archive, configurator, godot3, godot_texts, shared_file, interruption,
               json_languages, names, shared_translation, trial, web_languages)
from . import gamemaker_code, glossary, language_unreal, legacy, detection, scan, system, unreal_texts, web_names
from . import chosen_folder, gamemaker_native, main_character, rpgmaker_plugins, same_names, speakers, typed_words
from .backend import BackendError, NotInstalled, create_backend
from .outcome import LIVE, Outcome, set_ as _mark
from .project import (BACKUP_SUFFIX, Project, carry_fixes, data_folder, read_info, memory_path, restore_file,
                      untranslated)
from .project import FAST_SUFFIX, IN_PART, PREVIOUS_SUFFIX, find_info, remove_unfinished
from .characters import ASCII, lacks_letters, typical_letters, written_forms
from .text import DETAIL, is_readable_text, slug

PROFILES_FOLDER = None  # None = profiles/ among the user's data (project.data_folder); the tests change it
# Folder names too generic to serve as the game profile's name: the parent folder is used.
GENERIC_NAMES = {"game", "games", "gioco", "bin", "bin64", "win64", "win32", "x64", "x86", "app", "data",
                 "release", "build", "windows", "windowsnoeditor", "binaries", "resources", "content"}
# reasons of the outcomes (outcome.py), in words for the player
REASON_ANTICHEAT = ("The game has an anti-cheat system: adding or changing its files could get your account banned.")
SHEET_ANTICHEAT = ("The game has an anti-cheat system: PatchSmith doesn't change its files, so it can't set the "
                   "language.")
REASON_IL2CPP = ("It's a 32-bit Unity game compiled using IL2CPP that doesn't use Unity Localization's text tables: for "
                 "now PatchSmith translates the IL2CPP games without these tables only when they are 64-bit.")
REASON_ENCRYPTED = ("The game stores its text and code in an encrypted archive (%s), which is only unlocked while the "
                    "game is running. PatchSmith does not override the protections put in place by the developers, so "
                    "this game cannot be translated.")
REASON_TYRANO = ("The game is made with TyranoScript (TyranoBuilder), but its scenario files (.ks), which hold the "
                 "story, are missing or encrypted: PatchSmith does not override the protections put in place by the "
                 "developers.")
# what stays in the original language (profile["texts_left_in"]: a key of LEFT_IN, or the archive with the texts)
LEFT_IN_ARCHIVE = ("Only the texts in the files next to %s are translated: those inside it stay in the original "
                   "language.")
LEFT_IN_CODE = ("Some texts written in the game's code stay in the original language: the game may also use them to "
                "work, so PatchSmith does not change them.")
LEFT_IN_FILES = "Some of the game's files can't be read: their texts stay in the original language."
LEFT_IN_PLAIN = ("Many of the game's texts are kept in a way that Unreal can't translate: they stay in the original "
                 "language.")
LEFT_IN_IGNORED = ("This game is made with a recent version of Unreal, which may ignore the translation. Start the "
                   'game: if it is still in the original language, press "Restore originals".')
MAY_BE_IGNORED = ("This game is made with a recent version of Unreal, which may ignore the translation: its texts "
                  "would stay in the original language. You can try: the game's files are not changed, and \"Restore "
                  "originals\" removes the translation.")
LEFT_IN_LARGE = "A file of the game is too large to be read: its texts stay in the original language."
LEFT_IN_LETTERS = "The game draws some texts with pictures of the letters: they stay in the original language."
REASON_LETTERS = ("The game draws its texts with pictures of the letters, which PatchSmith can't change: they stay in "
                  "the original language.")
LEFT_IN_DRAWN = ("The game draws its sentences one line at a time: those longer than one line stay in the original "
                 "language.")
QUESTION_PROGRAM = ("Many of this game's texts are inside its program (%s): to translate them, PatchSmith has to "
                    'change it. It makes a backup first, and "Restore originals" puts it back exactly as it was.')
REASON_PROGRAM_UNKNOWN = ("The texts are inside the game's program, which PatchSmith can't read with certainty: to "
                          "avoid breaking the game, I'm not changing it.")
LEFT_IN_PROGRAM = ("Only the texts in the game's text files are translated: those inside its program stay in the "
                   "original language.")
REASON_GAMEMAKER_YYC = ("This GameMaker game keeps its texts inside its program (it was compiled with YYC), not in the "
                        "data file (data.win): PatchSmith cannot translate them.")
REASON_GAMEMAKER_UNKNOWN = ("The texts are inside the game's code (data.win), made with a version of GameMaker that "
                            "PatchSmith cannot read with certainty: to avoid breaking the game, I'm not changing it.")
REASON_GAMEMAKER_NONE = ("The texts are inside the game's code (data.win), but PatchSmith found none that it can "
                         "change without the risk of breaking the game.")
LEFT_IN_UNITY = ("Only the texts in the game's language tables are translated: the tool that translates the others "
                 "while you play can't start in this game.")
LEFT_IN_OTHER_FILES = ("Only the texts in the game's code are translated: those in its other files stay in the "
                       "original language.")
LEFT_IN_DATA = ("Only the texts in the game's text files are translated: those in its code (data.win) can't be read "
                "with certainty and stay in the original language.")
LEFT_IN_EXTERNAL = ("The texts that a plugin of the game keeps in files of its own (.csv or .txt) stay in the original "
                    "language.")
LEFT_IN_SCENARIO = ("Only the texts outside the scenario files (.ks) are translated: the story stays in the original "
                    "language.")
LETTER_BY_LETTER = ("This game's engine writes one letter at a time, from left to right: the texts in %s will be hard "
                    "to read.")
REASON_WITHOUT_ORIGINALS = ("The files in this folder are already PatchSmith's translation, but the game's original "
                            "files are not here. To get them back, have the store verify the game's files (on Steam: "
                            "Properties > Installed Files), then press \"Analyze and translate\" again.")
REASON_MOVED_AWAY = ("The game's files are no longer in this folder: only the copies of the originals are left. I'm "
                     "leaving them here: if you moved the game, put them next to its files.")
LEFT_IN_SMALL = ("Some small files of the game have too few texts to tell what they are for: they stay in the original "
                 "language.")
LEFT_IN_PART = ("Part of the game was already in %s. Of the texts that are still in %s only the whole sentences are "
                "translated: the short ones stay as they are.")
LEFT_IN = {"code": LEFT_IN_CODE, "files": LEFT_IN_FILES, ".ks": LEFT_IN_SCENARIO, "plain": LEFT_IN_PLAIN,
           "ignored": LEFT_IN_IGNORED, "large": LEFT_IN_LARGE, "letters": LEFT_IN_LETTERS, "drawn": LEFT_IN_DRAWN,
           "unity": LEFT_IN_UNITY, "other_files": LEFT_IN_OTHER_FILES, "data.win": LEFT_IN_DATA,
           "external": LEFT_IN_EXTERNAL, "program": LEFT_IN_PROGRAM, "small": LEFT_IN_SMALL}
# a game with a password or a riddle (see typed_words): without saying the word
NOTE_TYPED = "At some point the game can ask you to type a word: write it in the game's original language, %s."
REASON_WEB_LIVE = ("The game text is encrypted: PatchSmith translates it for you while you're playing, directly within "
                   "the game page, without needing to open the encrypted file. The first time a phrase appears, it "
                   "is in the original language for a moment, then translated; after that, it is always translated.")
REASON_CRC = "The game checks the integrity (CRC) of the text files: a modified file would not be loaded."
REASON_OLD_UNREAL = ("The game is made with an old version of Unreal (1, 2 or 3), which keeps its texts in another "
                     "way: PatchSmith translates the games made with Unreal 4 and 5.")
REASON_CONSOLE = ("It's a game made for %s, run on the PC by an emulator or a port: its texts are in the game's own "
                  "formats, not in those of a PC engine, and PatchSmith cannot translate them. If you have the disc, "
                  "check whether the version of another region already has your language, or look for a fan "
                  "translation patch.")
REASON_TWINE = ("The game is a story made with Twine (%s): the links between its passages are written inside the texts "
                "themselves, and translating them would leave links that lead nowhere.")
REASON_RPGMAKER_OLD = ("The game was made with RPG Maker 2000 or 2003, which keep their texts in another format: "
                       "PatchSmith translates the games made with RPG Maker XP, VX, VX Ace, MV and MZ.")
REASON_RPGMAKER_ENCRYPTED = ("The game's files are encrypted in one archive (%s), an option of RPG Maker that its "
                             "developers chose: PatchSmith does not override the protections put in place by the "
                             "developers, so this game cannot be translated.")
REASON_RPGMAKER_PACKED = ("The game made with RPG Maker is packed in a single file (%s): PatchSmith translates RPG "
                          "Maker games only when their folder with the texts (data) is there to read.")
REASON_RPGMAKER_UNREADABLE = ("The texts of this RPG Maker game are encrypted or in a form of their own (%s): "
                              "PatchSmith does not override the protections put in place by the developers, so this "
                              "game cannot be translated.")
REASON_BINARY_CATALOG = ("The game lists its files with text in a binary catalog (catalog.bin, used by newer Unity "
                         "games), which PatchSmith doesn't yet know how to read. I can't tell if a modified text file "
                         "would be loaded, so I don't make any changes.")
REASON_TABLES_WITHOUT_SOURCE = ("The game uses Unity Localization text tables, but not in the original language (%s): "
                                'its languages are %s. Choose one in "From:" and try again.')
REASON_GODOT_UNREADABLE = "I can't read the game's data package (Godot): %s."
REASON_GODOT_ENCRYPTED = "The game data package (Godot) is encrypted: PatchSmith does not bypass developer protections."
REASON_GODOT_NO_TEXTS = ("The game is made with Godot, but I haven't found any texts to translate in its scenes and "
                         "scripts.")
REASON_GODOT_WITHOUT_SOURCE = ("The game has no table of texts in the original language (%s): its languages are %s. "
                               'Choose one in "From:" and try again.')
REASON_GODOT_OVERRIDE = ("The developers of this game turned off the settings file (override.cfg) that PatchSmith adds "
                         "to Godot games, so the translation would never appear.")
REASON_GETTEXT_WITHOUT_SOURCE = ("The game keeps its texts in gettext catalogues, but there is none in the original "
                                 'language (%s): its languages are %s. Choose one in "From:" and try again.')
REASON_RENPY_PROTECTED = ("The game's scripts (Ren'Py) are encrypted or packed in the developer's own format: "
                          "PatchSmith does not bypass developer protections, so this game cannot be translated.")
REASON_RENPY_OLD = ("The game uses a version of Ren'Py (%s) that is too old for the translation files PatchSmith adds: "
                    "it takes Ren'Py 6.18 or newer.")
REASON_RENPY_VERSION = ("I can't tell which version of Ren'Py the game uses, so I can't be sure that it would read the "
                        "translation: I don't add anything.")
REASON_RENPY_FONTS = ("The game's fonts don't have the letters of this language (%s): the translation would show only "
                      "empty squares.")
# profile["live"] of Unity games: "service" = PatchSmith translates the new sentences while the game is played
# (the plugin starts xunity_service; it is the normal choice); "google" = XUnity asks Google by itself (only written
# by hand)
LIVE_CHOICES = ("service", "google", "none")  # none: chosen at the end of "Analyze and translate"


def _normalize(path):
    return os.path.normcase(os.path.abspath(path)).rstrip("\\/")


def _inside(child, parent):
    child, parent = _normalize(child), _normalize(parent)
    return child == parent or child.startswith(parent + os.sep)


def profiles_folder():
    return trial.path_of(("profiles",)) or PROFILES_FOLDER or data_folder("profiles")


def list_profiles():
    for path in sorted(glob.glob(os.path.join(glob.escape(profiles_folder()), "*.json"))):
        # <name>.stato.json: fingerprints of versions 0.1-0.2; <name>.controllo.json: the after-play check
        if path.endswith((".stato.json", ".controllo.json")):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = legacy.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):  # a damaged file (e.g. a list) is not a game profile: skipped like an unreadable one
            yield path, data


def find_profile(folder):
    """Game profile of the same game: same folder, or a folder that contains it or is contained in it (if it is still
    there: another version of the game may have taken its place, see same_games)."""
    exact, neighbors = [], []
    for path, profile in list_profiles():
        registered = profile.get("game_folder", "")
        if not registered:
            continue
        if _normalize(registered) == _normalize(folder):
            exact.append(path)
        elif _inside(folder, registered) or _inside(registered, folder) and os.path.isdir(registered):
            neighbors.append(path)
    if exact:
        return exact[0]
    return neighbors[0] if len(neighbors) == 1 else None


def _translated_here(folder):
    """True if a translated game is registered with exactly this folder."""
    path = find_profile(folder)
    return bool(path) and _normalize(_read_profile(path)["game_folder"]) == _normalize(folder)


def _own_folder(folder, log=None):
    """The folder of the game, if the chosen one is a part of it (see chosen_folder.above); otherwise the chosen one."""
    game = None if _translated_here(folder) else chosen_folder.above(folder)
    if game and log:
        log("  Game folder: %s" % game)
    return game or folder


def _several_games(folder):
    """How many games there are in the chosen folder if they are more than one (see chosen_folder.games), or 0."""
    found = 0 if _translated_here(folder) else len(chosen_folder.games(folder))
    return found if found > 1 else 0


def game_title(folder):
    """The game's name for people: that of its folder, or of the first one above that is not a generic one ("bin")."""
    parts = [p for p in os.path.abspath(folder).replace("\\", "/").split("/") if p]
    name = parts[-1] if parts else "gioco"
    for p in reversed(parts):
        if p.lower() not in GENERIC_NAMES:
            name = p
            break
    return name


def _base_name(folder):
    """The game profile's name for the folder, without the number that tells it apart from existing ones ('-2')."""
    return slug(game_title(folder))


def name_for_folder(folder):
    base = _base_name(folder)
    candidate, n = base, 2
    existing_names = {os.path.splitext(os.path.basename(p))[0] for p, _ in list_profiles()}
    while candidate in existing_names:
        candidate, n = "%s-%d" % (base, n), n + 1
    return candidate


# --- the same game in another folder (copied, moved, reinstalled) ----------------------------------------------

# executables that do not tell which game it is (programs common to many games)
_COMMON_EXECUTABLES = {"nw.exe", "electron.exe", "node.exe", "python.exe", "pythonw.exe", "notepad.exe", "elevate.exe",
                      "dotnet.exe", "7z.exe", "7za.exe", "qtwebengineprocess.exe", "cefsharp.browsersubprocess.exe",
                      "steamerrorreporter.exe", "steamerrorreporter64.exe",
                      # .NET published with its runtime (XNA/FNA/MonoGame games), Ren'Py, DOSBox/ScummVM, Squirrel
                      "createdump.exe", "zsync.exe", "zsyncmake.exe", "dosbox.exe", "scummvm.exe", "update.exe",
                      "squirrel.exe"}


def identity(folder, steam=True):
    """What recognizes the same game even in another folder (read-only, fast): {'exe': [lowercase names of the game's
    executables, down to two subfolders], 'unity': 'company/product' (Unity's app.info), 'steam': appid (Steam
    manifest, if the game is installed from Steam; with steam=False it is not looked for), 'name': the folder name as
    for the game profile, without the '-2'}. It stays in the game profile (profile['identity']): a moved game is
    recognized even when the previous folder is no longer there."""
    from . import language_unity
    from . import steam as steam_module
    output = {"name": _base_name(folder)}
    try:
        exe = sorted({e.rsplit("/", 1)[-1] for e in steam_module._folder_executables(folder)} - _COMMON_EXECUTABLES)
    except OSError:
        exe = []
    if exe:
        output["exe"] = exe[:20]
    try:
        data = language_unity.data_folder(folder)
        company, product = language_unity.company_product(data) if data else (None, None)
    except (OSError, ValueError):
        company = product = None
    if product:
        output["unity"] = "%s/%s" % (company or "", product)
    if steam:
        try:
            installed = steam_module.game_installed(folder)
        except Exception:  # noqa: BLE001 - Steam missing or unreadable: do without it
            installed = None
        if installed and installed.get("appid"):
            output["steam"] = str(installed["appid"])
    return output


def _without_number(name):
    return re.sub(r"-\d+$", "", name or "")


def same_game(a, b):
    """True if the two identities (see identity) belong to the same game. The surest data both have decides: the Unity
    product, then the Steam appid, then an executable with the same name; without any of these, the folder name. The
    '-2' is removed only from a game profile's name (from_profile: identity of an old game profile, of which only the
    name is known): 'game-2' as a folder is usually the sequel, not a copy."""
    for key in ("unity", "steam"):
        if a.get(key) and b.get(key):
            return str(a[key]).lower() == str(b[key]).lower()
    if a.get("exe") and b.get("exe"):
        return bool(set(a["exe"]) & set(b["exe"]))
    x, y = a.get("name") or "", b.get("name") or ""
    if not x or not y or "gioco" in (x, y):
        return False
    return (x == y or (bool(b.get("from_profile")) and _without_number(y) == x)
            or (bool(a.get("from_profile")) and _without_number(x) == y))


def _count_entries(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return 0
    return len(data) if isinstance(data, dict) else 0


def same_games(folder, dest_lang=None, test=False):
    """The game profiles of the same game (see same_game) in another folder, with translations saved in the
    'dest_lang' language, when this folder does not have a game profile yet: [{'profile', 'name', 'folder',
    'texts', 'moved'}], first the one with the most recently used translation memory. 'moved': that game
    profile's folder is no longer there (game moved or reinstalled elsewhere). test=True: the translation memories of
    the test translator ('fake' backend)."""
    if find_profile(folder):
        return []
    own, output = None, []
    for path, profile in list_profiles():
        registered = profile.get("game_folder")
        if not registered or not profile.get("name") or not profile.get("target_language"):
            continue
        moved = not os.path.isdir(registered)
        if _inside(folder, registered) or _inside(registered, folder) and not moved:
            continue
        if dest_lang and not language.same_variety(profile["target_language"], dest_lang):
            continue
        memory = memory_path(profile, test)
        texts = _count_entries(memory)
        if not texts:
            continue
        theirs = profile.get("identity") if isinstance(profile.get("identity"), dict) else None
        if theirs is None:  # game profile from before this version: from its folder, if still there, or from the name
            theirs = identity(registered, steam=False) if not moved else {"name": profile["name"], "from_profile": True}
        if own is None:
            own = identity(folder)
        if not same_game(own, theirs):
            continue
        try:
            date = os.path.getmtime(memory)
        except OSError:
            date = 0
        output.append((date, {"profile": path, "name": profile["name"], "folder": registered, "texts": texts,
                              "moved": moved}))
    return [v for _, v in sorted(output, key=lambda x: -x[0])]


def _move_profile(from_profile, folder, log):
    """The game profile's game was moved (its folder is no longer there): the game profile moves to the new folder,
    with the same translation memory. True if it did so."""
    try:
        profile = _read_profile(from_profile)
    except (OSError, ValueError):
        return False
    old_folder = profile.get("game_folder") if isinstance(profile, dict) else None
    if not old_folder or os.path.isdir(old_folder):
        return False
    profile["game_folder"] = os.path.abspath(folder).replace(os.sep, "/")
    profile["previous_folder"] = old_folder
    scan.save_json(from_profile, profile)
    log("Same game as \"%s\", which was in %s: I'm using its profile and its translations in this folder."
        % (profile.get("name"), old_folder))
    return True


def _copy_translations(from_profile, path, log):
    """The saved translations of the same game in another folder (translation memory and machine translations, the
    test ones too, and the copy of the XUnity cache) become those of this game profile, if it has none yet; the game's
    names removed or added by hand (do_not_translate) come along too. Returns the entries copied."""
    if _normalize(from_profile) == _normalize(path):
        return 0
    try:
        old, new = _read_profile(from_profile), _read_profile(path)
        if not language.same_variety(old["target_language"], new["target_language"]):
            return 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    copied = 0
    try:
        for test in (False, True):
            source, dest_lang = memory_path(old, test), memory_path(new, test)
            if not os.path.exists(source) or os.path.exists(dest_lang):
                continue
            for tail in (".json", ".automatiche.json", FAST_SUFFIX, PREVIOUS_SUFFIX, glossary.TAIL,
                         main_character.TAIL, speakers.TAIL, same_names.TAIL, shared_translation.RECEIVED,
                         shared_translation.FROM_SHARED):
                from_file, target_file = source[:-len(".json")] + tail, dest_lang[:-len(".json")] + tail
                if os.path.exists(from_file) and not os.path.exists(target_file):
                    # with the lock and on a temporary name: the other copy's translation memory may be in use
                    # (the open game is updating it) and no half-written file must be left here
                    data = shared_file.read_json(from_file)
                    if isinstance(data, dict):
                        shared_file.save_merging(target_file, dict(data), {})
            copied += _count_entries(dest_lang)
        cache = adapter_unity._memory_folder(old["name"])
        if os.path.isdir(cache) and not os.path.exists(adapter_unity._memory_folder(new["name"])):
            shutil.copytree(cache, adapter_unity._memory_folder(new["name"]))
    except (OSError, ValueError) as e:  # (disk full, damaged file): translate what is missing, as without it
        log("  ! I haven't been able to copy all the translations of \"%s\" (%s). I'll translate the remaining ones."
            % (old["name"], e))
    # the names not to translate: those chosen for the other copy (removed or added by hand) apply here too
    seen = [n for n in old.get("found_names") or [] if isinstance(n, str)]
    if old.get("do_not_translate") is not None:
        new["do_not_translate"] = list(dict.fromkeys(
            [n for n in old.get("do_not_translate") or [] if isinstance(n, str)] +
            [n for n in new.get("do_not_translate") or [] if isinstance(n, str) and n not in seen]))
        new["found_names"] = list(dict.fromkeys(seen + [n for n in new.get("found_names") or []
                                                            if isinstance(n, str)]))
    new["translations_from"] = old["name"]
    scan.save_json(path, new)
    if copied:
        log("I'm reusing the translations of \"%s\" (same game in %s): %d texts already translated."
            % (old["name"], old.get("game_folder"), copied))
    else:
        log('  (Translations of "%s" are not needed: this folder already has its own)' % old["name"])
    return copied


def game_supported(outcome):
    """(supported, web).

    web: Electron/NW.js, a web page with no other engines, RPG Maker MV/MZ or TyranoScript (they have an index.html).
    supported: translatable automatically. RPG Maker MV/MZ has its own procedure (_prepare_rpgmaker): its events mix
    dialogues and plugin commands (often Japanese words used as identifiers), which the generic rules cannot tell
    apart. The older RPG Makers are neither (XP, VX and VX Ace go through _prepare_rpgmaker too). Not supported: the
    web games whose texts are where PatchSmith cannot read them (see _out_of_reach).
    """
    engines = {r["name"] for r in outcome["results"] if r["section"] == "Engine"}
    containers = {r["name"] for r in outcome["results"] if r["section"] == "Container"}
    sdk = {r["name"] for r in outcome["results"] if r["section"] == "SDK"}
    web = bool(containers & {"Electron"} or sdk & {"NWJS"} or "RPG Maker MV/MZ" in outcome["framework_web"]
               or detection.tyrano(outcome) or engines == {"Web"})
    return web and not _out_of_reach(outcome), web


def _out_of_reach(outcome):
    """(where the game's texts are, reason for the player) if they are where PatchSmith cannot read them, even when it
    finds other readable files: a web game packed in one archive (app.asar, package.nw...) that is protected or
    damaged. Otherwise None. Without this, the menu of a manual or the data of a launcher would be translated and the
    game declared translated."""
    if outcome.get("packed_refusal"):
        return outcome["packed"].split("/")[-1], outcome["packed_refusal"]
    return None


# Text files or tables with fewer texts than WHOLE_GAME can be of only a part of the game (a menu, some tips): the
# others are looked for elsewhere, and they count if they are at least MIN_BESIDE and not fewer than those of the files.
WHOLE_GAME, MIN_BESIDE = adapter_unity_assets.WHOLE_GAME, adapter_unity_assets.MIN_TEXTS


def _left_in_note(where):
    """What stays in the original language: 'where' is a key of LEFT_IN, or the archive with the texts next to which
    are the only files translated (_out_of_reach)."""
    return LEFT_IN[where] if where in LEFT_IN else LEFT_IN_ARCHIVE % where


def _left_in(project):
    """What the player has to know of the texts that stay as they are in a translated game; "" if nothing."""
    where, dest = project.profile.get("texts_left_in"), project.profile["target_language"]
    if where:
        return _left_in_note(where)
    return LEFT_IN_PART % (language.label(dest), language.label(project.still_in)) if project.still_in and \
        language.only_sentences(project.still_in, dest) else ""


def _refuse_anticheat(folder, outcome, log):
    """The outcome of a game with an anti-cheat system: whatever its engine, nothing is added or changed. If it was
    translated before (the anti-cheat can come with an update of the game), "Restore originals" is proposed."""
    main = outcome.get("main_engine")
    engine = "web" if main in detection.WEB_ENGINES else (main or "").lower() or None
    if unity_engine(outcome):
        log("This game has an anti-cheat system: %s (risk of being banned)." % (
            "I won't modify its files" if unity_engine(outcome) == "il2cpp" else "I'm not installing a mod loader"))
    elif unreal_engine(outcome):
        log("This game has an anti-cheat system: I won't add modified paks (risk of a ban).")
    elif xna_engine(outcome):
        engine = "xna"
        log("This game has an anti-cheat system: I won't be adding any files (which could lead to a ban).")
    else:
        log("This game has an anti-cheat system: I don't modify its files (which could lead to a ban).")
    return None, _mark(outcome, "ANTICHEAT", REASON_ANTICHEAT, engine=engine,
                       actions=["restore"] if installed_translation(folder) else [])


def unity_engine(outcome):
    """'mono', 'il2cpp' or None if the game is not Unity."""
    if outcome.get("main_engine") != "Unity":
        return None
    sdk = {r["name"] for r in outcome["results"] if r["section"] == "SDK"}
    return "il2cpp" if "UnityIL2CPP" in sdk else "mono"


def unreal_engine(outcome):
    return outcome.get("main_engine") == "Unreal"


def _prepare_unreal(folder, existing, origin, dest_lang, outcome, log, backend="google"):
    """Game profile for an Unreal game: the .locres files, or the texts of the assets of a game that has none, are
    translated and a patch pak is added."""
    if language_unreal.old_engine(folder):
        log("  " + REASON_OLD_UNREAL)
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_OLD_UNREAL, engine="unreal", actions=["create_report"])
    info = adapter_unreal.analyze(folder)
    if not info["paks"]:
        log("I can't find the game's .pak archives.")
        return None, _mark(outcome, "NOT_SUPPORTED", "I can't find the .pak files containing the data for this Unreal "
                                                      "game.",
                            engine="unreal", actions=["create_report"])
    for problem in info["problems"]:
        log("  ! " + problem)
    if not info["versions"]:
        return None, _mark(outcome, "NOT_SUPPORTED", "The game's data archives (.pak) are in a format that PatchSmith "
                                                      "doesn't yet recognize (a newer version, or encrypted "
                                                      "archives).", engine="unreal",
                            actions=["create_report"])
    if info["signed"]:  # said now, not after translating everything
        return None, _mark(outcome, "NOT_SUPPORTED", "The game's paks are signed (.sig files): the game would reject "
                                                      "an added pak.", engine="unreal", actions=["create_report"])
    # the texts are looked for before creating the game profile: a game without them does not leave an empty game
    # profile, and an unreadable pak does not stop the search in the others
    skipped, sources, reason, left_in = [], [], "", []
    wanted = _replaced_before(existing, origin, dest_lang, backend == "fake")
    if wanted is False:
        wanted = adapter_unreal.culture_to_replace(folder, origin, dest_lang)
    try:
        sources = adapter_unreal.find_sources(folder, log, skipped, wanted=wanted, left_in=left_in)
        sources[0][0].read_file(sources[0][1])
    except adapter_unreal.UnrealError as e:
        sources, reason = [], str(e)
    skipped = list(dict.fromkeys(skipped))
    if skipped:
        log("  ! %d archives not read (skipped): %s" % (len(skipped), "; ".join(skipped[:3])))
    if not sources:
        log("  " + reason)
        if reason == unreal_texts.REASON_NO_TEXTS and (skipped or language_unreal.loose_files(folder)):
            # the .locres files are there (outside the archives) or might be in the archives that cannot be read
            reason = ("The game text files (.locres) are in files that PatchSmith doesn't yet know how to translate "
                      "(outside of the .pak archives, or in archives in a newer or encrypted format).")
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="unreal", actions=["create_report"])
    if existing:
        profile = _read_profile(existing)
        profile.update({"engine": "unreal", "source_language": origin, "target_language": dest_lang,
                        "backend": backend})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
                   "engine": "unreal", "source_language": origin, "target_language": dest_lang,
                   "backend": backend, "file": []}
        path = os.path.join(profiles_folder(), name + ".json")
    for key, value in (("texts_left_in", left_in[0] if left_in else None), ("replaced_language", wanted)):
        profile.pop(key, None)
        if value:
            profile[key] = value
    scan.save_json(path, profile)
    if adapter_unreal.may_ignore_pak(folder):
        log("  ! " + MAY_BE_IGNORED)
    if unreal_texts.reason(sources):
        log("== 2/3 Unreal: I'll translate the texts of the game's data and put them in an additional patch pak")
    else:
        log("== 2/3 Unreal: I'll translate the localization files (.locres) and put them in an additional patch pak")
    return path, outcome


def _replaced_before(existing, origin, dest_lang, test):
    """The language that the translation already made of this Unreal game takes the place of (None: the native one, as
    always up to version 0.7.1), or False if it is to be chosen. With another one the saved translations, and the fixes
    made by hand, would be of no use: only the player changes it ("From", "Start over")."""
    if not existing or origin != language.AUTO:
        return False
    profile = _read_profile(existing)
    if (profile.get("engine"), profile.get("source_language"), profile.get("target_language")) != (
            "unreal", language.AUTO, dest_lang):
        return False
    try:
        with open(memory_path(profile, test), encoding="utf-8") as f:
            return profile.get("replaced_language") if json.load(f) else False
    except (OSError, ValueError):
        return False


def unreal_full(profile_path, log=print, network=True, backend="google", outcome=None):
    """Translates the .locres files (network=True: new texts too; False: only from the translation memory) and writes
    the pak. backend="fake": test without network, with the separate test translation memory. The outcome goes
    into outcome["outcome"]."""
    profile = _read_profile(profile_path)
    folder, a = profile["game_folder"], profile["target_language"]
    wanted = profile.get("replaced_language")  # (see culture_to_replace; not in the profiles made up to version 0.7.1)
    sources, texts, culture = adapter_unreal.texts_to_translate(folder, log, wanted)
    src_lang = profile.get("source_language") or language.AUTO
    if src_lang == language.AUTO:
        base = culture.split("-")[0]
        src_lang = base if base in language.NAMES else culture
        if unreal_texts.reason(sources):
            log("  Original game language: %s (%s)" % (language.label(src_lang), language.detect(texts)[1]))
        else:
            log("  Original game language (from the .locmeta file): %s" % language.label(src_lang))
    if src_lang.split("-")[0] == a.split("-")[0]:
        log("  The game is already in %s: nothing to translate." % language.already_label(src_lang, a))
        _mark(outcome, "NOTHING_TO_DO", _reason_already_in(src_lang, a), engine="unreal")
        return False
    project = Project(profile_path, log, test=(backend == "fake"))
    failed = project.translate_texts(texts, _translator(backend, log), src_lang, a) if network else 0
    interruption.check()
    refused = {}
    n = adapter_unreal.install(folder, a, profile["name"], project.for_game(), log, refused=refused, wanted=wanted)
    # translations with characters the game's fonts lack: into problemi.json as for the other engines (those written
    # by PatchSmith are redone at the next translation without those characters)
    _note_refused(project, texts, refused, adapter_unreal.pak_name(a))
    _write_outcome(outcome, project, texts, bool(n), "unreal", reason=unreal_texts.reason(sources) if n else "",
                   refused=refused)
    if n:
        _unreal_notes(outcome, profile, sources, log)
    return bool(n) and not failed and not refused


def _note_refused(project, texts, refused, file):
    """Into problemi.json, after writing, the translations with characters that the game's fonts can't draw ({text:
    characters}), as Project.apply does for the other engines."""
    project._refused = {t: {"reason": "characters that the game's fonts can't draw: %s" % " ".join(m), "file": file,
                            "do_not_use": m} for t, m in refused.items()}
    project._applied = {t for t in texts if isinstance(project.memory.get(t), str) and t not in refused}
    project._record_applied()


def _unreal_notes(outcome, profile, sources, log):
    """Completes the outcome of an Unreal game with a translation: the language to select, if it is not simply English
    as in most games, and what the player will still see in the original language."""
    manifest = adapter_unreal.read_manifest(profile["game_folder"]) or {}
    # (<folder of the target>/<culture>/<target>.locres)
    replaced = (manifest.get("cultures") or [sources[0][1].split("/")[-2]])[0]
    where = ["ignored"] if adapter_unreal.refuses_lone_pak(profile["game_folder"]) else []
    where += [profile["texts_left_in"]] if profile.get("texts_left_in") else []
    notes = [_left_in_note(w) for w in where]
    for note in notes:
        log("  ! " + note)
    e = (outcome or {}).get("outcome")
    if e is None:
        return
    if profile.get("replaced_language") or not all(
            language.same_language(c, "en") for c in [replaced, *(manifest.get("cultures") or ())]):
        e.extra["original_language"] = language.known_label(replaced)
    if notes:
        e.extra["left_in"] = where[0]
        e.reason = "\n".join(([e.reason] if e.code != "OK" and e.reason else []) + notes)
        e.code = "PARTIAL" if e.code == "OK" else e.code


def _without_alphabet(folder, dest_lang, chars, outcome, engine, log):
    """(None, outcome) to stop at once if none of the game's fonts has the alphabet of the language: no translation
    could be written. None if one of them has it or it is not known. chars: reads the characters of the fonts; only for
    a language with an alphabet of its own (in the others the missing letters are replaced: see characters.py)."""
    if adapter_renpy.draws(ASCII, dest_lang):
        return None
    found = chars(folder)
    if found is not None:  # a font can have only capitals, or only small letters: the game changes the texts itself
        found = found.union(*map(str.swapcase, found))
    if adapter_renpy.draws(found, dest_lang):
        return None
    return _refuse_alphabet(folder, dest_lang, outcome, engine, log)


def _refuse_alphabet(folder, dest_lang, outcome, engine, log):
    reason = REASON_RENPY_FONTS % language.label(dest_lang)
    log("  " + reason)
    return None, _mark(outcome, "NOT_SUPPORTED", reason, engine=engine, actions=(
        ["restore"] if installed_translation(folder) else []) + ["create_report"])


def xna_engine(outcome):
    return outcome.get("main_engine") in ("XNA", "FNA", "MonoGame")


def _prepare_xna(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False):
    """Game profile for an XNA/FNA/MonoGame game with localized .NET resources. None if it has none at all."""
    info = adapter_xna.analyze(folder)
    for problem in info["problems"]:
        log("  ! " + problem)
    if not info["resource_sets"]:
        if info["problems"]:  # there are localized resources, but not usable (e.g. signed assemblies)
            return None, _mark(outcome, "NOT_SUPPORTED", "The game's text resources are signed (strong-named "
                                                          "assemblies): PatchSmith can't translate them yet.",
                                engine="xna", actions=["create_report"])
        log("  No localized .NET resources (.resources with satellites): trying the generic text search.")
        return None
    stop = None if dest_lang.split("-")[0].lower() in adapter_xna.present_languages(info["resource_sets"]) else \
        _without_alphabet(folder, dest_lang, adapter_xna.all_font_chars, outcome, "xna", log)
    if stop:
        return stop
    if existing:
        profile = _read_profile(existing)
        profile.update({"engine": "xna", "source_language": origin, "target_language": dest_lang,
                        "backend": backend, "translate_anyway": translate_anyway})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
                   "engine": "xna", "source_language": origin, "target_language": dest_lang,
                   "backend": backend, "file": [], "translate_anyway": translate_anyway}
        path = os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    log("== 2/3 .NET: I'll translate the text resources and add them as a satellite assembly (keeping the original "
        "game files intact)")
    return path, outcome


def xna_full(profile_path, log=print, network=True, backend="google", outcome=None):
    """Translates the .NET resources (network=True: new texts too; False: only from the translation memory) and writes
    the satellites. The outcome goes into outcome["outcome"]."""
    profile = _read_profile(profile_path)
    folder, a = profile["game_folder"], profile["target_language"]
    resource_sets, texts = adapter_xna.texts_to_translate(folder, log)
    src_lang = profile.get("source_language") or language.AUTO
    if src_lang == language.AUTO:
        src_lang, reason = language.detect(texts)
        log("  Original game language: %s (%s)" % (language.label(src_lang), reason))
    if src_lang.split("-")[0] == a.split("-")[0]:
        log("  The game is already in %s: nothing to translate." % language.already_label(src_lang, a))
        _mark(outcome, "NOTHING_TO_DO", _reason_already_in(src_lang, a), engine="xna")
        return False
    if not profile.get("translate_anyway") and a.split("-")[0].lower() in adapter_xna.present_languages(resource_sets):
        cultures = adapter_xna.present_cultures(resource_sets)
        log("  The game already has an official translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(cultures, a) or a))
        _mark(outcome, "OFFICIAL", _reason_official(a, cultures), engine="xna",
              actions=["choose_language", "translate_anyway"])
        return False
    project = Project(profile_path, log, test=(backend == "fake"))
    failed = project.translate_texts(texts, _translator(backend, log), src_lang, a) if network else 0
    interruption.check()
    refused = {}
    n = adapter_xna.install(folder, src_lang, a, profile["name"], project.for_game(), log, refused)
    _note_refused(project, texts, refused, adapter_xna.MANIFEST)
    _write_outcome(outcome, project, texts, bool(n), "xna", refused=refused)
    return bool(n) and not failed and not refused


def godot_engine(outcome):
    return outcome.get("main_engine") == "Godot"


def _beside_tables(pck, all_items, source, dest_lang):
    """The texts of a Godot game that its tables do not have, see godot_texts.beside_tables (none if they can't be
    read: the tables do), True if they are only those of its dialogues, how many sentences stay out, and True if the
    tables have so few texts that one of their languages is not a translation of the game (unless its other files are
    in that language too)."""
    names = all_items.get(language.best(all_items, source)) or max(all_items.values(), key=len, default=[])
    try:
        beside, stories, outside = godot_texts.beside_tables(pck, names, all_items, source) if names else ({}, False, 0)
    except (adapter_godot.GodotError, OSError):
        return {}, False, 0, False
    return beside, stories, outside, bool(beside) and \
        len(beside) >= 3 * len(godot_texts.texts_of_tables(pck, names)) and \
        not godot_texts.translated_beside(pck, source, dest_lang)


def _prepare_godot(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False):
    """Game profile of a Godot game: with Godot's translation tables (see adapter_godot) or, if it has none, with the
    texts of its scripts and scenes (see godot_texts); with both if the tables have only a few of its texts. None, None
    if the game has no package, one that can't be read or no texts: the generic route of text files is tried (some
    games keep them next to the executable), and the player reads why the translation inside the game is not possible
    (outcome["no_text_reason"])."""

    def without_texts(reason):
        outcome["no_text_reason"] = reason
        log("  " + reason)
        return None, None

    try:
        pck = adapter_godot.find_pck(folder)
    except (adapter_godot.GodotError, OSError) as e:
        return without_texts(_reason_godot(e))
    if pck is None:
        log("  Godot: no data package in the game folder")
        return None, None
    root = os.path.dirname(os.path.abspath(pck.path))
    if _normalize(root) != _normalize(folder):
        log("Game folder: %s" % root)
        folder = root
        existing = existing or find_profile(folder)
    try:
        all_items = adapter_godot.tables(pck)
    except OSError as e:
        return without_texts(_reason_godot(e))
    log(DETAIL + "  Godot %s, package %s, translation tables: %s" % (
        pck.version(), os.path.relpath(pck.path, folder), ", ".join(sorted(all_items)) or "none"))
    source = origin if origin and origin != language.AUTO else "en"
    others = adapter_godot.other_packages(folder, pck)
    if others:
        log("  Other packages of the game, which I don't read: %s. If it shows their texts, they are translated the "
            "next time or stay in the original language" % ", ".join(others[:5]))
    beside, stories, outside, few = _beside_tables(pck, all_items, source, dest_lang)
    if any(language.same_language(c, dest_lang) for c in all_items) and not translate_anyway and not few:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(all_items, dest_lang)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, all_items), engine="godot",
                            actions=["choose_language", "translate_anyway"])
    if beside:
        log(("  The game's tables do not have its dialogues: also translating the %d in their files" if stories else
             "  The game's tables have only a few of its texts: also translating the %d in its scenes and scripts")
            % len(beside))
        source = _source_of(beside, origin, log)
    code = language.best(all_items, source)
    try:  # (gettext catalogues: the texts of the original language are the messages themselves)
        messages = adapter_godot.source_messages(pck, all_items) if code is None else []
    except (adapter_godot.GodotError, OSError) as e:
        return without_texts(_reason_godot(e))
    if code is None and all_items and not messages and not beside:
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_GODOT_WITHOUT_SOURCE % (
            language.label(source), ", ".join(_language_name(c) for c in sorted(all_items))), engine="godot",
            actions=["create_report"])
    if not adapter_godot.accepts_override(pck):
        log("  " + REASON_GODOT_OVERRIDE)
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_GODOT_OVERRIDE, engine="godot", actions=["create_report"])
    entry = {"pck": os.path.relpath(pck.path, folder).replace(os.sep, "/")}
    if outside >= godot_texts.MANY_OUTSIDE:
        entry["outside"] = outside
    try:
        if beside:
            texts = list(beside)
            if stories:
                entry["stories"] = True
            if code and godot_texts.texts_of_tables(pck, all_items[code]):
                entry["tables"] = all_items[code]
            elif messages:
                entry["sources"] = True
        elif messages:
            texts = messages
        elif all_items:
            adapter_godot.texts_of(pck, all_items[code])
            entry.update(tables=all_items[code], language=code)
        else:
            texts = list(godot_texts.templates(godot_texts.texts_of(pck, log, source)))
    except (adapter_godot.GodotError, OSError) as e:
        return without_texts(_reason_godot(e))
    if beside or messages or not all_items:
        if not texts:
            return without_texts(REASON_GODOT_NO_TEXTS)
        code = source if beside else _source_of(texts, origin, log)
        if language.same_language(code, dest_lang):
            log("  The game is already in %s: nothing to translate." % language.already_label(code, dest_lang))
            return None, _mark(outcome, "NOTHING_TO_DO", _reason_already_in(code, dest_lang), engine="godot")
        entry.update({"sources" if messages and not beside else "texts": True}, language=code)
    if existing:
        profile = _read_profile(existing)
        before = profile.get("godot") or {}
        if before.get("seen") and entry.get("texts"):  # the texts seen while playing: they are not in the game's files
            entry["seen"] = before["seen"]
        profile.update({"engine": "godot", "godot": entry, "file": [], "source_language": origin,
                        "target_language": dest_lang, "backend": backend,
                        "game_folder": os.path.abspath(folder).replace(os.sep, "/")})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "godot",
                   "godot": entry, "source_language": origin, "target_language": dest_lang,
                   "backend": backend, "file": []}
        path = os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    if not entry.get("texts"):
        log("== 2/3 Godot: Text tables in %d languages (%s); I will translate the one in %s, without modifying the "
            "game files"
            % (len(all_items), ", ".join(sorted(all_items)), language.label(code)))
    else:
        log("== 2/3 Godot: %d texts in the game's scenes and scripts; the game files are not modified" % len(texts))
    return path, outcome


def _with_outside(reason, entry, log):
    """The reason of the outcome, also with the sentences of the game that its tables do not have."""
    if not entry.get("outside"):
        return reason
    more = ("%d sentences of the game are not in its translation tables: if it shows them, they stay in the original "
            "language." % entry["outside"])
    log("  ! " + more)
    return reason + "\n" + more


def _source_of(texts, origin, log):
    """The original language of these texts: the chosen one, unless it is "Automatic" or they are surely in another
    (they have a different alphabet)."""
    detected, reason = language.detect(texts)
    if origin and origin != language.AUTO and (language.same_language(detected, origin) or "words" in reason):
        return origin
    log("  Original game language: %s (%s)" % (language.label(detected), reason))
    return detected


def _reason_godot(e):
    """What the player reads when the game's package can't be read (e: the error of adapter_godot)."""
    return REASON_GODOT_ENCRYPTED if isinstance(e, adapter_godot.Encrypted) else REASON_GODOT_UNREADABLE % e


def _godot_package(path):
    """The game's package (Pck); if an update moved it, for example from the executable to a .pck, the new one of the
    same folder."""
    try:
        return adapter_godot.Pck(path)
    except (adapter_godot.NotAPackage, FileNotFoundError):
        pck = adapter_godot.find_pck(os.path.dirname(path), depth=0)
        if pck is None:
            raise
        return pck


def _godot_texts(pck_path, entry):
    """(the texts of the game's tables of the source language, the languages of the game, its package and the names of
    those tables), as they are now: after an update of the game the package can have others, or no longer be readable
    (GodotError)."""
    try:
        pck = _godot_package(pck_path)
        # (a game update can add or rename some; the profiles made up to version 0.2.3 only have the first one)
        present = adapter_godot.tables(pck)
        if entry.get("sources"):
            names, texts = [], adapter_godot.source_messages(pck, present)
        else:
            names = present.get(entry["language"]) or entry.get("tables") or [entry["table"]]
            texts = adapter_godot.texts_of(pck, names)
    except adapter_godot.GodotError as e:
        raise adapter_godot.GodotError(_reason_godot(e)) from e
    if not adapter_godot.accepts_override(pck):
        raise adapter_godot.GodotError(REASON_GODOT_OVERRIDE)
    return texts, present, pck, names


def _godot_templates(pck_path, entry, add_seen, log):
    """(the texts of a game without tables {source: Template}, its package), as they are now. add_seen: also
    those seen while playing since the last time, which go into the profile (entry["seen"])."""
    try:
        pck = _godot_package(pck_path)
        texts = godot_texts.texts_of(pck, log, entry.get("language"), stories=bool(entry.get("stories")))
    except adapter_godot.GodotError as e:
        raise adapter_godot.GodotError(_reason_godot(e)) from e
    if not adapter_godot.accepts_override(pck):
        raise adapter_godot.GodotError(REASON_GODOT_OVERRIDE)
    new = godot_texts.new_seen(os.path.dirname(pck_path), entry) if add_seen else []
    if new:
        log("  Texts seen while playing, to be added: %d" % len(new))
        entry["seen"] = (entry.get("seen") or []) + new
    found = godot_texts.templates(texts, entry.get("seen") or [])
    log("  Texts in the game's scenes and scripts: %d" % len(found))
    return found, pck


def godot_complete(profile_path, log=print, network=True, backend="google", outcome=None):
    """Translates the tables of the source language, or the texts of a game without tables (network=True) and puts
    override.cfg, the script and the translations next to the executable (see adapter_godot). network=False: only the
    translations already in memory (Reapply)."""
    profile = _read_profile(profile_path)
    folder, a, entry = profile["game_folder"], profile["target_language"], profile["godot"]
    if system.game_open(folder):
        log("The game is open: close it and try again.")
        _mark(outcome, "GAME_OPEN", "The game is open.", engine="godot", actions=["close_game"])
        return False
    pck_path = os.path.join(folder, *entry["pck"].split("/"))
    root = os.path.dirname(pck_path)
    in_tables = []
    if entry.get("texts"):
        found, pck = _godot_templates(pck_path, entry, network, log)
        if entry.get("tables") or entry.get("sources"):  # (few texts: see _beside_tables)
            in_tables, present, _pck, names = _godot_texts(pck_path, entry)
            found = godot_texts.outside_tables(found, pck, present, in_tables)
            log("  Text in the game table: %d" % len(in_tables))
        texts = list(dict.fromkeys([*found, *in_tables]))
        if network:  # (with the texts seen while playing that were added)
            scan.save_json(profile_path, profile)
    else:
        texts, present, pck, names = _godot_texts(pck_path, entry)
        log("  Text in the game table: %d" % len(texts))
    src_lang = entry["language"]
    test = backend == "fake"
    project = Project(profile_path, log, test=test)
    failed = 0
    if network:
        translator = _translator(backend, log)
        if not test and backend not in ("none", profile.get("backend")):
            profile["backend"] = backend
            scan.save_json(profile_path, profile)
        failed = project.translate_texts(texts, translator, src_lang, a)
    translations = {t: project.plain(project.memory[t]) for t in texts if isinstance(project.memory.get(t), str)}
    if system.game_open(folder):
        log("  ! The game was opened in the meantime: close it and press 'Reapply' (the translations are already "
            "saved).")
        _mark(outcome, "GAME_OPEN", "The game was opened while I was working: the translations are saved but not in "
                                       "the game yet.", engine="godot", actions=["close_game", "reapply"])
        return False
    if entry.get("texts"):
        contents, lost = godot_texts.dictionary(found, translations, in_tables, godot_texts.line_ids(pck))
        script = godot_texts.SCRIPT_GD
        if pck.major == godot3.MAJOR:
            script, contents["fonts"] = godot3.script_texts(), godot3.fonts_for(a)
            if in_tables:
                contents.update(godot3.table_contents(pck, names, translations))
        elif in_tables:
            contents["table_language"] = (language.best(present, src_lang) or src_lang).replace("-", "_")
        adapter_godot.install_texts(root, script, contents, [src_lang, a], len(translations) - len(lost), pck.path, log)
        log("  If other texts appear while playing, PatchSmith notes them and translates them the next time.")
        _write_outcome(outcome, project, texts, True, "godot", reason=_with_outside(
            "Start the game as usual: the texts appear in %s." % language.label(a), entry, log))
        if failed:
            _after_attempts(outcome, log)
        return not failed
    adapter_godot.install(root, src_lang, translations, a, log, present=present, pck=pck, names=names,
                          sources=bool(entry.get("sources")))
    _write_outcome(outcome, project, texts, True, "godot", reason=_with_outside(
        "In the game, keep the %s language selected: the texts appear in %s." % (
            language.label(src_lang), language.label(a)), entry, log))
    if failed:
        _after_attempts(outcome, log)
    return not failed


def renpy_engine(outcome):
    return outcome.get("main_engine") == "RenPy"


def _prepare_renpy(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False):
    """Game profile of a Ren'Py game (see adapter_renpy). None if the folder has no complete Ren'Py game (the generic
    search is tried)."""
    games = adapter_renpy.find_games(folder)
    if not games:
        log("  Ren'Py: I can't find the game's scripts next to its executable: trying the generic text search.")
        return None
    if len(games) > 1:
        reason = "The folder contains %d Ren'Py games: choose the folder of just one." % len(games)
        log(reason)
        return None, _mark(outcome, "WRONG_FOLDER", reason, engine="renpy")
    if os.path.normcase(games[0]) != os.path.normcase(os.path.abspath(folder)):
        log("  Game folder: %s" % games[0])
        folder = games[0]
        existing = existing or find_profile(folder)
    game = adapter_renpy.Game(folder)
    version = ".".join(str(n) for n in game.version) if game.version else "?"
    log(DETAIL + "  Ren'Py %s, scripts in %s, archives: %s" % (
        version, os.path.basename(game.scripts), ", ".join(os.path.basename(a.path) for a in game.archives) or "none"))
    for name, reason in game.refused:
        log("  ! %s: I don't open it (%s)" % (name, reason))
    if game.version is None or game.version < adapter_renpy.MIN_VERSION:
        reason = REASON_RENPY_OLD % version if game.version else REASON_RENPY_VERSION
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="renpy", actions=["create_report"])
    log("  Reading the game's scripts...")
    found = adapter_renpy.read_texts(game, dest_lang, log, interruption.check)
    if not found.own:
        reason = REASON_RENPY_PROTECTED if game.refused or found.protected else _reason_no_text(outcome, folder)
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="renpy", actions=["create_report"])
    official = None if translate_anyway else found.official(dest_lang)
    if official:
        official = adapter_csv.column_language(official) or dest_lang
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(official))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, [official]), engine="renpy",
                            actions=["choose_language", "translate_anyway"])
    if not adapter_renpy.draws(adapter_renpy.font_chars(game, found, log), dest_lang) \
            and not adapter_renpy.other_font(game, dest_lang):
        reason = REASON_RENPY_FONTS % language.label(dest_lang)
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="renpy", actions=["create_report"])
    data = {"engine": "renpy", "file": [], "source_language": origin, "target_language": dest_lang, "backend": backend,
            "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
            "renpy": {"version": version, "titles": sorted(found.titles)}}
    if existing:
        profile = _read_profile(existing)
        _put_back_excluded(folder, [v["path"] for v in profile.get("file", []) if v.get("path")], log)
        seen = (profile.get("renpy") or {}).get("seen")
        if seen:  # the texts noted while playing: they are not in the game's scripts
            data["renpy"]["seen"] = seen
        profile.update(data)
        path = existing
    else:
        name = name_for_folder(folder)
        profile = dict(data, name=name)
        path = os.path.join(profiles_folder(), name + ".json")
    # the game's name, as it is written in its scripts: it stays as it is also inside the sentences
    profile["do_not_translate"] = list(dict.fromkeys((profile.get("do_not_translate") or []) + [
        t for t in sorted(found.titles) if t not in (profile.get("found_names") or [])]))
    profile["found_names"] = list(dict.fromkeys((profile.get("found_names") or []) + sorted(found.titles)))
    typed_words.note(profile, found.typed)
    scan.save_json(path, profile)
    log("== 2/3 Ren'Py: the translation will be added as new files (keeping the original game files intact)")
    log("  Texts of the game: %d, of Ren'Py's own menus: %d" % (found.own, len(found.entries) - found.own))
    return path, outcome


def renpy_full(profile_path, log=print, network=True, backend="google", outcome=None):
    """Translates the texts of a Ren'Py game (network=True; False: only the translations already saved, Reapply) and
    adds the scripts with the translations to the game (see adapter_renpy)."""
    profile = _read_profile(profile_path)
    folder, a = profile["game_folder"], profile["target_language"]
    if system.game_open(folder):
        log("The game is open: close it and try again.")
        _mark(outcome, "GAME_OPEN", "The game is open.", engine="renpy", actions=["close_game"])
        return False
    game = adapter_renpy.Game(folder)
    found = adapter_renpy.read_texts(game, a, log, interruption.check)
    entry = profile.setdefault("renpy", {})
    new, before = adapter_renpy.new_seen(folder, entry) if network else [], entry.get("seen") or []
    if new:
        log("  Texts seen while playing, to be added: %d" % (
            len(adapter_renpy.with_seen(found, before + new).entries) -
            len(adapter_renpy.with_seen(found, before).entries)))
        entry["seen"] = before + new
        scan.save_json(profile_path, profile)
    found = adapter_renpy.with_seen(found, before + new)
    texts = found.sources()
    detected, reason = language.detect(found.dialogues or texts)
    src_lang = asked = profile.get("source_language") or language.AUTO
    # another alphabet than the one of the chosen language: the texts are certainly not in that language
    if src_lang == language.AUTO or (not language.same_language(detected, src_lang) and "words" not in reason):
        src_lang = detected
        log("  Original game language: %s (%s)" % (language.label(src_lang), reason))
    still_in = language.left_in(found.dialogues or texts, src_lang, a) if asked == language.AUTO else None
    if language.same_language(src_lang, a) and not still_in:
        log("  The game is already in %s: nothing to translate." % language.already_label(src_lang, a))
        _mark(outcome, "NOTHING_TO_DO", _reason_already_in(src_lang, a), engine="renpy")
        return False
    test = backend == "fake"
    project = Project(profile_path, log, test=test)
    project.set_typed(found.typed)
    project.still_in = still_in
    if still_in:
        src_lang, texts = still_in, [t for t in texts if project.to_do(t)]
        log("  " + IN_PART % (language.label(a), len(texts), language.label(src_lang)))
    project.origin = src_lang
    failed = 0
    if network:
        translator = _translator(backend, log)
        if not test and backend not in ("none", profile.get("backend")):
            profile["backend"] = backend
            scan.save_json(profile_path, profile)
        project.note_speakers(found.said, texts=texts)
        failed = project.translate_texts(texts, translator, src_lang, a, found.hints())
    interruption.check()
    if system.game_open(folder):
        log("  ! The game was opened in the meantime: close it and press 'Reapply' (the translations are already "
            "saved).")
        _mark(outcome, "GAME_OPEN", "The game was opened while I was working: the translations are saved but not in "
                                       "the game yet.", engine="renpy", actions=["close_game", "reapply"])
        return False
    allowed = adapter_renpy.font_chars(game, found, log)
    translations = {t: project.plain(project.memory.get(t)) for t in texts}
    if test:  # the "[it]" of the test translator would be a variable for Ren'Py
        translations = {t: v.replace("[%s] " % a, "(%s) " % a) if isinstance(v, str) else v
                        for t, v in translations.items()}
    other = adapter_renpy.other_font(game, a, translations) if lacks_letters(allowed, translations, a) \
        else None
    if other:
        allowed = allowed | other.chars
        log("  The game's fonts lack some letters of the translation: they are drawn with another font (%s)" % (
            other.file or other.name))
    same = {}
    pairs, refused = adapter_renpy.usable(found, translations, allowed, a, same)
    # translations the game could not show: into problemi.json as for the other engines (redone the next time)
    project._refused = {t: {"reason": why, "file": adapter_renpy.FOLDER, "do_not_use": missing}
                        for t, (why, missing) in refused.items()}
    project._applied = {t for t in texts if isinstance(project.memory.get(t), str) and t not in refused}
    project._record_applied()
    if not pairs:
        log("  There are no translations to add to the game yet.")
        _write_outcome(outcome, project, texts, False, "renpy", refused=refused)
        return False
    others = game.languages()
    adapter_renpy.install(game, dict(same, **pairs) if others else pairs, a, log, other, every=not found.language_menu,
                          typed_in=found.typed_in)
    if len(refused) == 1:
        log("  One translation was left out because the game could not show it (%r: %s)" % (
            next(iter(refused))[:50], next(iter(refused.values()))[0]))
    elif refused:
        log("  %d translations were left out because the game could not show them (e.g. %r: %s)" % (
            len(refused), next(iter(refused))[:50], next(iter(refused.values()))[0]))
    # a game with a language menu may start in another language (config.default_language), which gives way to the
    # translation as the original one does (see adapter_renpy.START_SCRIPT_WORDS)
    start = found.start if found.language_menu else None
    done = "Start the game as usual: the texts appear in %s." % language.label(a) if start or not found.language_menu \
        or not others else "In the game, the language to select is the original one (%s): its texts appear in %s." % (
            language.label(src_lang), language.label(a))
    missing = list(filter(None, [*_reason_renpy_missing(game, found), _left_in(project)]))
    for r in missing:
        log("  ! " + r)
    _log_typed(project, log)
    log("  If other texts appear while playing, PatchSmith notes them and translates them the next time.")
    if 0 < found.built < MANY_BUILT:
        log("  Texts that the game's code puts together while playing, which stay in the original language: %d"
            % found.built)
    if outcome is not None:
        _write_outcome(outcome, project, texts, True, "renpy", reason=done)
        e = outcome["outcome"]
        if others and found.language_menu:
            e.extra["original_language"] = language.label(src_lang)
            if start in others:
                e.extra["start_language"] = language.label(others[start]) if others[start] else start
        if refused:
            e.extra["discarded"] = len(refused)
        if e.code == "OK" and (refused or missing):
            _mark(outcome, "PARTIAL", "\n".join(([_reason_discarded(len(refused))] if refused else []) + missing),
                  engine="renpy", written=True, translated_items=e.translated_items - len(refused),
                  remaining=len(refused), remaining_examples=list(refused)[:20], extra=e.extra)
        elif missing:
            e.reason = "\n".join([e.reason] + missing)
    if failed:
        _after_attempts(outcome, log)
    return not failed and not refused and not missing


MANY_BUILT = 20  # texts put together by the code of a Ren'Py game: from here on the player is told


def _reason_renpy_missing(game, found):
    """What of a Ren'Py game stays in the original language although every text read is translated: whole sentences."""
    output = []
    if len(found.unread) == 1:
        output.append("One of the game's scripts can't be read: its texts stay in the original language.")
    elif found.unread:
        output.append("%d of the game's scripts can't be read: their texts stay in the original language."
                      % len(found.unread))
    if len(game.refused) == 1:
        output.append("One of the game's archives is in a format of its own, which I don't open: if it has dialogues, "
                      "they stay in the original language.")
    elif game.refused:
        output.append("%d of the game's archives are in a format of their own, which I don't open: if they have "
                      "dialogues, these stay in the original language." % len(game.refused))
    if found.variable == 1:
        output.append("One dialogue contains a value that is only known while playing: it stays in the original "
                      "language.")
    elif found.variable:
        output.append("%d dialogues contain values that are only known while playing: they stay in the original "
                      "language." % found.variable)
    if found.built >= MANY_BUILT:  # (fewer are in the log: some may be for the developers)
        output.append("%d texts are put together by the game while playing: they stay in the original language."
                      % found.built)
    return output


def _translated_files(existing):
    """True if the game has text files translated on request with the generic search (e.g. by a version that did not
    know the gettext catalogues): they go on that way, or their translations and the user's fixes would no longer reach
    the game. After "Restore originals" the catalogues are looked at."""
    profile = _read_profile(existing) if existing else {}
    return any(read_info(os.path.join(profile["game_folder"], *v["path"].split("/")))
               for v in profile.get("file") or () if v.get("path"))


def _prepare_gettext(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False):
    """Game profile of a game with gettext catalogues (see adapter_gettext). None if it has none, or almost no texts in
    them (the generic search is tried)."""
    groups = adapter_gettext.find_groups(folder)
    found = [(g, adapter_gettext.source_of(g, origin)) for g in groups]
    codes = sorted({c for g in groups for c in g.languages()})
    texts = adapter_gettext.texts_of([x for x in found if x[1]])
    if not groups or not texts and not all(x[1] is None for x in found) or \
            texts and len(texts) < adapter_gettext.MIN_TEXTS:
        return None
    log(DETAIL + "  gettext: %s; languages: %s" % (", ".join(g.pattern for g in groups), ", ".join(codes)))
    main = max(groups, key=lambda g: len(g.messages()))
    if adapter_gettext.official(main, dest_lang)[1] >= 0.5 and not translate_anyway:
        code = adapter_gettext.official(main, dest_lang)[0]
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(adapter_gettext.language_code(code)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, map(adapter_gettext.language_code, codes)),
                           engine="gettext", actions=["choose_language", "translate_anyway"])
    if not texts:
        reason = REASON_GETTEXT_WITHOUT_SOURCE % (language.label("en" if origin in (None, language.AUTO) else origin),
                                                  ", ".join(map(_language_name, codes)))
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="gettext", actions=["create_report"])
    found = [x for x in found if x[1]]
    src_lang = max(found, key=lambda x: len(x[1].texts))[1].language
    if language.same_language(src_lang, dest_lang):
        log("  The game is already in %s: nothing to translate." % language.already_label(src_lang, dest_lang))
        return None, _mark(outcome, "NOTHING_TO_DO", _reason_already_in(src_lang, dest_lang), engine="gettext")
    name = os.path.splitext(os.path.basename(existing))[0] if existing else name_for_folder(folder)
    profile = _read_profile(existing) if existing else {"name": name}
    profile.update({"game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "gettext", "file": [],
                    "source_language": origin, "target_language": dest_lang, "backend": backend,
                    "gettext": {"patterns": [g.pattern for g, _ in found], "language": src_lang,
                                "translate_anyway": translate_anyway}})
    path = existing or os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    log("== 2/3 Gettext catalogues in %d languages: %d texts to translate from %s" % (
        len(codes), len(texts), language.label(src_lang)))
    return path, outcome


def gettext_full(profile_path, log=print, network=True, backend="google", outcome=None):
    """Translates the gettext catalogues of the game and adds the one of the target language, also in the place of the
    original language (see adapter_gettext). network=False: only the translations already saved (Reapply)."""
    profile = _read_profile(profile_path)
    folder, a, entry = profile["game_folder"], profile["target_language"], profile["gettext"]
    if system.game_open(folder):
        log("The game is open: close it and try again.")
        _mark(outcome, "GAME_OPEN", "The game is open.", engine="gettext", actions=["close_game"])
        return False
    test = backend == "fake"
    project = Project(profile_path, log, test=test)
    if not trial.running():
        adapter_gettext.refresh(project)
    found = [(g, adapter_gettext.source_of(g, profile.get("source_language")))
             for g in adapter_gettext.find_groups(folder, entry["patterns"])]
    found = [x for x in found if x[1]]
    texts = adapter_gettext.texts_of(found)
    if not texts:
        raise adapter_gettext.GettextError("The game's text catalogues are no longer there: press \"Analyze and "
                                           "translate\" to look for its texts again.")
    if network:
        translator = _translator(backend, log)
        if not test and backend not in ("none", profile.get("backend")):
            profile["backend"] = backend
            scan.save_json(profile_path, profile)
        project.translate_texts(texts, translator, entry["language"], a, adapter_gettext.contexts_of(found, a))
    interruption.check()
    if system.game_open(folder):
        log("  ! The game was opened in the meantime: close it and press 'Reapply' (the translations are already "
            "saved).")
        _mark(outcome, "GAME_OPEN", "The game was opened while I was working: the translations are saved but not in "
                                       "the game yet.", engine="gettext", actions=["close_game", "reapply"])
        return False
    translations = {t: project.plain(project.memory[t]) for t in texts if isinstance(project.memory.get(t), str)}
    if not translations:
        log("  There are no translations to add to the game yet.")
        _write_outcome(outcome, project, texts, False, "gettext")
        return False
    adapter_gettext.install(project, found, translations, a, bool(entry.get("translate_anyway")), log)
    _write_outcome(outcome, project, texts, True, "gettext", reason="In the game, select %s or, if the menu does not "
                   "have it, %s: the texts appear in %s." % (language.endonym(a) or language.label(a),
                                                             language.label(entry["language"]), language.label(a)))
    if outcome is not None:
        outcome["outcome"].extra["new_catalogue"] = {"name": language.endonym(a) or language.label(a),
                                                     "original": language.label(entry["language"])}
    if len(translations) < len(texts):
        _after_attempts(outcome, log)
    return len(translations) == len(texts)


def gamemaker_engine(outcome):
    return outcome.get("main_engine") == "GameMaker"


def _prepare_gamemaker(folder, existing, origin, dest_lang, outcome, log, backend="google",
                       translate_anyway=False, consent=False):
    """Game profile for a GameMaker game with external localization files. None if it has none."""
    roots = gamemaker.roots(folder)
    if len(roots) > 1:
        log("The folder contains %d GameMaker games: choose the folder of just one." % len(roots))
        return None, _mark(outcome, "WRONG_FOLDER", "The folder contains %d GameMaker games: choose the folder "
                                                          "of just one." % len(roots), engine="gamemaker")
    if roots and os.path.normcase(roots[0]) != os.path.normcase(os.path.abspath(folder)):
        log("  Game folder: %s" % roots[0])
        folder = roots[0]
        if not existing:
            existing = find_profile(folder)
            _accept_updates(existing, backend, log)
    found = adapter_gamemaker.localization_file(folder)
    sources, languages, base = adapter_gamemaker.choose_sources(found, origin, folder)
    fmt = "lines"
    if not sources:  # a JSON file for each language (e.g. Forager: local/english.json, local/french.json...)
        json_found = adapter_gamemaker.language_json_files(folder, log)
        json_sources, json_languages, base_json = adapter_gamemaker.choose_sources(json_found, origin, folder)
        if json_sources:
            found, sources, languages, base, fmt = json_found, json_sources, json_languages, base_json, "json"
    tables = {}
    if not sources:  # CSV tables with one column for each language (e.g. translations.csv: id,english,french...)
        tables = {r: f for r, f in adapter_csv.tables(folder).items() if f.source(origin)[0] is not None}
        if tables:
            sources, fmt = sorted(tables), "csv"
            found = {}
            base = tables[sources[0]].source(origin)[1]
            languages = set()
            for f in tables.values():
                languages |= f.full_languages(f.source(origin)[0])
            log("  Text table with one column per language: %s" % ", ".join(sources))
    if not sources:
        log("  No recognized localization file found: attempting generic text search." if not found else
            "  There are localization files, but I don't recognize the ones for the original language: I'll try a "
            "generic search.")
        return None
    if any(language.same_language(c, dest_lang) for c in languages) and not translate_anyway:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(languages, dest_lang)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, languages), engine="gamemaker",
                            actions=["choose_language", "translate_anyway"])
    stop = _without_alphabet(folder, dest_lang, adapter_gamemaker.all_font_chars, outcome, "gamemaker", log)
    if stop:
        return stop
    log("  Original-language text files: %d (other languages in the game: %s)"
        % (len(sources), ", ".join(sorted(languages - {base})) or "none"))
    if base and base != "en" and "en" in languages:
        log("  ! I'm translating the files in %s: In the game, you'll need to select that language, not English."
            % language.label(base))
    before = [v for v in _read_profile(existing).get("file", []) if v.get("path")] if existing else []
    if fmt == "lines":
        entries = [{"path": r, "format": "lines"} for r in sources]
    elif fmt == "csv":
        entries = [{"path": r, "format": "csv", "localization": True,
                 "column": tables[r].header[tables[r].source(origin)[0]].strip().lstrip("\ufeff")}
                for r in sources]
    else:
        entries = _json_entries(folder, found, sources, log, dest_lang)
    officials = adapter_gamemaker.official_letters(folder, found, sources) if fmt != "csv" else \
        _table_letters(tables, origin)
    if existing:
        profile = _read_profile(existing)
        profile.update({"engine": "gamemaker", "source_language": origin, "target_language": dest_lang,
                        "backend": backend, "file_language": base, "official_letters": officials,
                        "file": entries + [v for v in before if v.get("format") == "gamemaker-code"],
                        "game_folder": os.path.abspath(folder).replace(os.sep, "/")})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
                   "engine": "gamemaker", "source_language": origin, "target_language": dest_lang,
                   "backend": backend, "file": entries, "file_language": base, "official_letters": officials}
        path = os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    asked = _add_gamemaker_code(path, log, outcome, consent)
    # files translated by a previous game profile (e.g. experimental) that must not be translated now
    now = {v["path"] for v in _read_profile(path)["file"]}
    _put_back_excluded(folder, [v["path"] for v in before if v["path"] not in now], log)
    if asked:
        if not existing:  # (until the answer nothing changes: the translations of another copy can still be reused)
            os.remove(path)
        return asked
    _note_unread_files(path, log)
    log("== 2/3 GameMaker: I translate the original language text files (automatic backup of the originals)")
    return path, outcome


def _code_entry(folder, data, texts, program=None):
    """The game profile entry of the texts written in the code of a GameMaker game (texts: gamemaker_code.CodeTexts;
    with YYC they are in its program: gamemaker_native.NativeTexts)."""
    entry = {"path": os.path.relpath(program or data, folder).replace(os.sep, "/"), "format": "gamemaker-code"}
    if program:
        entry["data_file"] = os.path.relpath(data, folder).replace(os.sep, "/")
    if texts.codes:
        entry["codes"] = texts.codes
    return entry


EXPERIMENTAL = "experimental"


def _program_of(folder, data, log):
    """The program with the texts of a YYC game, or None if it can't be read or changed."""
    found = gamemaker_native.programs_of(folder, untranslated(data))
    if len(found) > 1:
        log("  The game's folder has more than one program: I'm only translating %s" % os.path.basename(found[0]))
    return found[0] if found else None


def _program_closed(folder, consent, outcome, log):
    """True if the texts inside the program of a game must stay as they are: on this PC it can't be changed, or the
    user does not want to (outcome["program_closed"]). consent: True, False (not asked yet) or None (no, or there is
    nobody to ask)."""
    for problem in configurator.executable_checks():
        log("  " + problem)
        return True
    if trial.running() or consent is not None or configurator.has_consent(folder):  # (a trial writes nothing)
        return False
    outcome["program_closed"] = True
    return True


def _ask_program(folder, program, outcome, consent, log, files=False):
    """Before translating the texts found inside the program of a game: None if it can be changed, or the outcome with
    the question for the user. files: the game also has other files to translate (EXPERIMENTAL: not known ones)."""
    if consent and not trial.running() and not configurator.has_consent(folder):
        configurator.save_consent(folder)
    if trial.running() or configurator.has_consent(folder):
        return None
    question = QUESTION_PROGRAM % os.path.basename(program)
    log("  " + question)
    outcome = dict(outcome, needs_consent=True, program=True)
    return None, _mark(outcome, "NOT_SUPPORTED", question, engine="gamemaker",
                       extra={"change_program": True, "other_files": files or False})


def _add_gamemaker_code(profile_path, log, outcome, consent=False):
    """A GameMaker game whose text files have only a part of its texts can have the others in its code: if so, they go
    into the game profile too, or, if the code can't be read, that they stay in the original language. Returns None, or
    the outcome with a question for the user (see _ask_program)."""
    profile = _read_profile(profile_path)
    folder = profile["game_folder"]
    data = adapter_gamemaker.data_file(folder)
    before = [v for v in profile["file"] if v.get("format") == "gamemaker-code"]
    profile["file"] = [v for v in profile["file"] if v not in before]
    profile.pop("texts_left_in", None)
    scan.save_json(profile_path, profile)
    known = {x[2] for x in Project(profile_path, lambda _m: None).game_texts()} if data else ()
    enough = max(MIN_BESIDE, len(known)) if len(known) < WHOLE_GAME else max(WHOLE_GAME, len(known) // 4)
    if not data:
        return None
    interruption.check()
    program = None
    try:
        original = untranslated(data)
        yyc = gamemaker.compiled_natively(original)
        if yyc or len(known) >= WHOLE_GAME:  # (first of all, the sentences that there are: it takes little)
            if len(gamemaker_code.sentences(original) - known) < enough:
                return None
        if yyc:
            program = _program_of(os.path.dirname(data), data, log)
            if not program or _program_closed(folder, consent, outcome, log):
                profile["texts_left_in"] = "program"
                scan.save_json(profile_path, profile)
                return None
            texts = _read_program(program, data, log)
        else:
            texts = gamemaker_code.read(original)
        beside = {t for _, t in texts.units} - known
        if len(beside) >= enough:
            asked = _ask_program(folder, program, outcome, consent, log, files=True) if program else None
            if asked:
                profile["texts_left_in"] = "program"
                profile["file"] += before  # (until the answer nothing changes)
                scan.save_json(profile_path, profile)
                return asked
            log("  The game's text files have %d texts: also translating the %d in its code (%s)" % (
                len(known), len(beside), os.path.basename(program or data)))
            profile["file"].append(_code_entry(folder, data, texts, program))
            if texts.some_stay():
                profile["texts_left_in"] = "code"
    except gamemaker_code.UnknownCode as e:
        log(DETAIL + "  Code not read: %s" % e)
        if len(gamemaker_code.sentences(untranslated(data)) - known) >= enough:
            profile["texts_left_in"] = "program" if program else "data.win"
    except (OSError, gamemaker.GameMakerError) as e:
        log(DETAIL + "  %s" % e)
    scan.save_json(profile_path, profile)
    return None


def _unread_files(folder, data, known, origin, log):
    """True if a part of the texts of a GameMaker game is in files that PatchSmith does not translate (see
    adapter_gamemaker.unread_files): their names go in the log."""
    try:
        unread = adapter_gamemaker.unread_files(folder, untranslated(data), known, origin) if data else []
    except (OSError, gamemaker.GameMakerError) as e:
        log(DETAIL + "  %s" % e)
        return False
    if unread:
        log("  ! The game also has texts in files that stay in the original language: %s" % (
            ", ".join(unread[:3]) + (", ..." if len(unread) > 3 else "")))
    return bool(unread)


def _note_unread_files(profile_path, log):
    """The same, for a game whose text files are translated: what stays goes into the game profile."""
    profile = _read_profile(profile_path)
    folder = profile["game_folder"]
    if _unread_files(folder, adapter_gamemaker.data_file(folder), {v["path"] for v in profile["file"]},
                     profile.get("file_language") or profile.get("source_language"), log) \
            and profile.get("texts_left_in") in (None, "code"):  # (the others already say that many texts stay)
        profile["texts_left_in"] = "files"
        scan.save_json(profile_path, profile)


def _read_program(program, data, log):
    log("  Reading the texts inside the game's program (%s): it takes one or two minutes" % os.path.basename(program))
    return gamemaker_native.read(untranslated(program), untranslated(data))


def _prepare_gamemaker_code(folder, existing, origin, dest_lang, outcome, log, backend="google",
                            translate_anyway=False, other_files=(), consent=False):
    """Game profile for a GameMaker game without text files: the texts written in its code, in data.win (see
    gamemaker_code) or, with YYC, in its program (see gamemaker_native). (None, outcome) with the reason if they can't
    be translated. other_files: how many texts each of the files that PatchSmith does not know has; None if the code
    does not have more."""
    data = adapter_gamemaker.data_file(folder)
    if data is None:
        return None
    folder = os.path.dirname(data)
    existing = existing or find_profile(folder)
    log("== 2/3 GameMaker: texts written in the game's code (%s)" % os.path.basename(data))
    interruption.check()
    reason, texts, program = None, None, None
    try:
        if gamemaker.compiled_natively(untranslated(data)):
            program = _program_of(folder, data, log)
            found = len(gamemaker_code.sentences(untranslated(data)))
            if program and (not other_files or found >= max(MIN_BESIDE, sum(other_files))):
                if _program_closed(folder, consent if other_files else False, outcome, log):
                    return None if other_files else (None, _mark(
                        outcome, "NOT_SUPPORTED", configurator.executable_checks()[0], engine="gamemaker",
                        actions=["restore"] if installed_translation(folder) else []))
                texts = _read_program(program, data, log)
        texts = texts or gamemaker_code.read(untranslated(data))
    except gamemaker_code.UnknownCode as e:
        log(DETAIL + "  Code not read: %s" % e)
        reason = REASON_PROGRAM_UNKNOWN if program else REASON_GAMEMAKER_UNKNOWN
    except gamemaker.GameMakerError as e:
        log(DETAIL + "  %s" % e)
        reason = REASON_GAMEMAKER_YYC
    if texts and not texts.units:
        reason = REASON_GAMEMAKER_NONE
    if other_files and (reason or len(texts.units) < max(MIN_BESIDE, sum(other_files))):
        log("  The game's other files have more texts than its code")
        return None
    if reason:
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="gamemaker", actions=(
            ["restore"] if installed_translation(folder) else []) + ["create_report"])
    languages = {c for c, n in texts.languages().items() if n >= 5}
    if dest_lang and len(languages) > 1 and any(language.same_language(c, dest_lang) for c in languages) \
            and not translate_anyway:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(languages, dest_lang)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, languages), engine="gamemaker",
                           actions=["choose_language", "translate_anyway"])
    stop = _without_alphabet(folder, dest_lang, adapter_gamemaker.all_font_chars, outcome, "gamemaker", log)
    if stop:
        return stop
    uncertain = texts.uncertain()
    log("  Texts that the game shows: %d (left as they are, because the game may also use them to work: %d)"
        % (len(texts.units), len(uncertain)))
    for why, n in collections.Counter(texts.kept.values()).most_common(12):
        log(DETAIL + "    not translated, %s: %d" % (why, n))
    asked = _ask_program(folder, program, outcome, consent, log, files=other_files and EXPERIMENTAL) if program \
        else None
    if asked:
        return asked
    profile = _read_profile(existing) if existing else {"name": name_for_folder(folder)}
    for key in ("file_language", "official_letters", "texts_left_in"):
        profile.pop(key, None)
    profile.update({"game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "gamemaker",
                    "source_language": origin, "target_language": dest_lang, "backend": backend,
                    "file": [_code_entry(folder, data, texts, program)]})
    unread = _unread_files(folder, data, (), origin if origin != language.AUTO else texts.source, log)
    if other_files or unread or texts.some_stay():
        profile["texts_left_in"] = "other_files" if other_files or unread else "code"
    path = existing or os.path.join(profiles_folder(), profile["name"] + ".json")
    scan.save_json(path, profile)
    return path, outcome


def _rpgmaker_folder(root, folder):
    """The game's folder, with its program: often above the texts ('root': www/ in MV, resources/app/ with Electron).
    That is the folder where the program is looked for, before writing, to see if the game is open. Without a program
    (e.g. the version for browsers): the one that contains www/, or 'root'."""
    above = root
    while not glob.glob(os.path.join(glob.escape(above), "*.exe")):
        if os.path.basename(above).lower() not in adapter_rpgmaker.NESTED:
            is_www = os.path.basename(root).lower() == "www" and _normalize(root) != _normalize(folder)
            return os.path.dirname(root) if is_www else root
        above = os.path.dirname(above)
    return above


def _prepare_rpgmaker(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False,
                      packed_in=None):
    """Game profile for a game made with RPG Maker (MV and MZ: adapter_rpgmaker; XP, VX and VX Ace: adapter_rgss, with
    the same functions): its data files, with what is needed to write them (profile["rpgmaker"]: length of the lines,
    font, names that must stay as they are...). None if the game is not one of them; (None, outcome) with the reason if
    it cannot be translated. packed_in: the archive.Workspace with the files of a packed game."""
    base = packed_in.folder if packed_in else folder  # where the files are read
    inside = packed_in.root if packed_in else folder
    adapter, roots, archives = adapter_rpgmaker, adapter_rpgmaker.roots(inside), []
    if not roots and (not outcome.get("main_engine") or "RPGMaker" in [r["name"] for r in outcome["results"]]):
        roots, archives = adapter_rgss.roots(inside)
        adapter = adapter_rgss if roots else adapter
    main = adapter_rpgmaker.main_root(roots, inside) if len(roots) > 1 else None
    if main:
        log("  Other copies of the game in this folder stay as they are: %s" % ", ".join(
            os.path.relpath(r, base).replace(os.sep, "/") for r, _ in roots if r != main[0]))
        roots = [main]
    if len(roots) > 1:
        reason = "The folder contains %d RPG Maker games: choose the folder of just one." % len(roots)
        log(reason)
        return None, _mark(outcome, "WRONG_FOLDER", reason, engine="rpgmaker")
    encrypted = adapter_rgss.archive_of(roots[0][0] if roots else None, archives)
    if encrypted:
        reason = REASON_RPGMAKER_ENCRYPTED % os.path.basename(encrypted)
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="rpgmaker", actions=["create_report"])
    if not roots and "RPG Maker MV/MZ" in outcome["framework_web"]:  # never with the generic rules, which break it
        reason = "The RPG Maker game is too far inside this folder: choose the game's own folder."
        log(reason)
        return None, _mark(outcome, "WRONG_FOLDER", reason, engine="rpgmaker")
    if not roots:
        engine = outcome.get("main_engine")
        web = {r["name"] for r in outcome["results"]}.intersection(detection.WEB_ENGINES)
        packed = adapter_rpgmaker.packed(folder) if web or engine in (None, "RPGMaker") else None
        evidence = [e for r in outcome["results"] if r["name"] == "RPGMaker" for e in r["evidence"]]
        if not packed and evidence and all(e.lower().endswith(".rpgsave") for e in evidence):
            # MV's saved games without the engine's files: they are inside the program, by a packer not recognized
            programs = glob.glob(os.path.join(glob.escape(folder), "*.exe"))
            packed = os.path.basename(max(programs, key=os.path.getsize)) if programs else None
            engine = None
        reason = REASON_RPGMAKER_PACKED % packed if packed else REASON_RPGMAKER_OLD if engine == "RPGMaker" else None
        if not packed and any("rgss" in e.lower() for e in evidence):  # XP, VX or VX Ace, without its folder Data
            reason = REASON_RPGMAKER_UNREADABLE % "Data"
        if reason is None:
            return None
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="rpgmaker", actions=["create_report"])
    root, version = roots[0]
    game = folder if packed_in else _rpgmaker_folder(root, folder)
    if _normalize(game) != _normalize(folder):
        log("  Game folder: %s" % game)
        folder = base = game
        existing = existing or find_profile(folder)
    # some games keep the sentences in a file for each language, or in a table, and the events only have their names
    found = adapter_gamemaker.language_json_files(base)
    tables = {r: f for r, f in adapter_csv.tables(base).items() if f.source(origin)[0] is not None}
    languages = set(found.values())
    for f in tables.values():
        languages |= f.full_languages(f.source(origin)[0])
    if any(language.same_language(c, dest_lang) for c in languages) and not translate_anyway:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(languages, dest_lang)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, languages), engine="rpgmaker",
                            actions=["choose_language", "translate_anyway"])
    log("== 2/3 RPG Maker %s: reading the game's texts" % version)
    profile = _read_profile(existing) if existing else {}
    analysis = adapter.analyse(base, root, version, profile.get("rpgmaker"))
    unreadable = analysis.unreadable
    if any("/system." in p.lower() for p, _ in unreadable) or 2 * len(unreadable) > len(adapter.data_files(root)) or \
            not adapter.data_files(root) or adapter is adapter_rgss and adapter_rgss.without_scripts(root, unreadable):
        reason = REASON_RPGMAKER_UNREADABLE % (unreadable[0][0] if unreadable else "data")
        log("  " + reason)
        for p, why in unreadable[:5]:
            log(DETAIL + "  %s: %s" % (p, why))
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="rpgmaker", actions=["create_report"])
    if len(unreadable) == 1:
        log("  ! A data file is not readable and stays as it is: %s" % unreadable[0][0])
    elif unreadable:
        log("  ! %d data files are not readable and stay as they are: %s" % (
            len(unreadable), ", ".join(p for p, _ in unreadable[:3])))
    if adapter is adapter_rgss and not adapter_rgss.draws(base, analysis.settings, dest_lang):
        reason = REASON_RENPY_FONTS % language.label(dest_lang)
        log("  " + reason)
        return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="rpgmaker", actions=["create_report"])
    entries = [{"path": p, "format": "rpgmaker"} for p, _ in analysis.files]
    if found:
        sources = adapter_gamemaker.choose_sources(found, origin, base)[0]
        entries += _json_entries(base, found, sources, log)
    entries += [{"path": r, "format": "csv", "localization": True,
                 "column": tables[r].header[tables[r].source(origin)[0]].strip().lstrip("\ufeff")}
                for r in sorted(tables)]
    if not entries:
        log("No translatable text found using current tools.")
        return None, _mark(outcome, "NOT_SUPPORTED", _reason_no_text(outcome, folder), engine="rpgmaker",
                           actions=["create_report"])
    settings = analysis.settings
    in_code = rpgmaker_plugins.code_texts(root) if adapter is adapter_rpgmaker else []
    page = adapter is adapter_rpgmaker and _page_entry(
        root, base, analysis.kept + (settings["plugins"] or {}).get("leave", []) + in_code, settings["names"])
    if page:
        entries.append(page)
    _put_back_previous(profile, folder, entries, log)
    log("  Files with texts to translate: %d" % len(entries))
    # (not the names of one character: the game also draws the sentences like that, one at a time)
    on_screen = [t for t in analysis.kept if page and len(t) > 1]
    original = [t for t in analysis.kept if t not in on_screen]
    if on_screen:
        log("  Names that the game's plugins or scripts may look up: %d (e.g. %s). They stay as they are in the files, "
            "and are translated when they appear on the screen" % (len(on_screen), ", ".join(on_screen[:5])))
    if len(original) == 1:
        log("  One name stays in the original because the game's plugins or scripts may look it up: %s" % original[0])
    elif original:
        log("  %d names stay in the original because the game's plugins or scripts may look them up (e.g. %s)" % (
            len(original), ", ".join(original[:5])))
    if analysis.plugins:
        log("  Texts that the game's plugins show to the player: %d (the plugins' other values stay as they are: they "
            "may be names of files or settings)" % analysis.plugins)
    if page and in_code:
        log("  Texts written in the game's code: %d. They are translated when they appear on the screen" % len(in_code))
    if settings["word_wrap"] == "on":
        log(DETAIL + "  The game wraps the messages by itself (plugin): the translation has no line breaks of its own")
    else:
        log(DETAIL + "  Longest lines, in letters: messages %d, with a face %d, descriptions %d" % tuple(
            settings["join"][k] for k in ("message", "face", "help")))
    log(DETAIL + "  Game font: %s" % (analysis.fonts or "not found, the lines are measured roughly"))
    name = profile.get("name") or name_for_folder(folder)
    profile = dict({"name": name}, **profile)
    profile.update({"game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "rpgmaker",
                    "source_language": origin, "target_language": dest_lang, "backend": backend, "file": entries,
                    "rpgmaker": settings})
    typed_words.note(profile, analysis.typed)
    for key in ("game_engine", "texts_left_in"):  # (of the generic search)
        profile.pop(key, None)
    external = adapter_rpgmaker.external_texts(root, [os.path.join(base, *r.split("/")) for r in tables]) \
        if adapter is adapter_rpgmaker else 0
    if external >= adapter_rpgmaker.ENOUGH_LEFT:
        log("  Sentences in files that only the game's plugins read, which stay in the original: %d" % external)
        profile["texts_left_in"] = "external"
    elif analysis.in_code >= adapter_rpgmaker.ENOUGH_LEFT:
        log("  Sentences written in the game's scripts, which stay in the original: %d" % analysis.in_code)
        profile["texts_left_in"] = "code"
    path = existing or os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    return path, outcome


def _page_entry(root, base, texts, proper):
    """The entry of the page of an RPG Maker MV or MZ game, or of a TyranoScript one, with the texts that can't be
    changed in its files because its code may use them as names: those written in the code, and the names that it looks
    up. A script in the page translates them when they appear on the screen (see injector.js). proper: the names that
    are not translated. None if there is nothing to translate, or no page."""
    page = os.path.join(root, "index.html")
    found = {adapter_webui.normalize(t): None for t in texts if t.strip() not in proper}
    found = [t for t in found if len(t) > 1]
    return {"path": os.path.relpath(page, base).replace(os.sep, "/"), "format": "web-ui", "texts": found} \
        if found and os.path.isfile(page) else None


def _put_back_previous(profile, folder, entries, log):
    """The files of the old experimental translation, which also changed names the game looks up, go back to the
    original (those that are not among the entries of the new game profile, or have another format there)."""
    earlier = profile.get("game_folder") or folder  # (it may have been a folder above this one)
    formats = {_normalize(os.path.join(folder, v["path"])): v["format"] for v in entries}
    before = [v["path"] for v in profile.get("file", []) if v.get("path") and not archive.split(v["path"])
              and v.get("format", "json") != formats.get(_normalize(os.path.join(earlier, v["path"])))]
    if before:
        _put_back_excluded(earlier, before, lambda m: log(DETAIL + m))
        back = [r for r in before if not read_info(os.path.join(earlier, *r.split("/")))]
        log("  Files translated by the previous procedure put back to the original: %d (the translations stay saved)"
            % len(back))


def _prepare_tyrano(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway, packed_in):
    """Game profile for a game made with TyranoScript (see adapter_tyrano): its scenario files, with what is needed to
    write them (profile["tyrano"]). None if the game is not one of them; (None, outcome) with the reason if it cannot
    be translated. packed_in: the archive.Workspace with the files of a packed game."""
    if not detection.tyrano(outcome):
        return None
    base = packed_in.folder if packed_in else folder
    roots = adapter_tyrano.roots(packed_in.root if packed_in else folder)
    log("== 2/3 TyranoScript: reading the game's texts")
    root = min(roots, key=lambda r: (r.count(os.sep), r)) if roots else None
    if len(roots) > 1:
        log("  Other copies of the game in this folder stay as they are: %s" % ", ".join(
            os.path.relpath(r, base).replace(os.sep, "/") for r in roots if r != root))
    analysis = adapter_tyrano.Analysis(root) if root else None
    if not analysis or not analysis.files or len(analysis.unreadable) > len(analysis.scenarios) / 2:
        log("  " + REASON_TYRANO)
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_TYRANO, engine="tyrano", actions=["create_report"])
    languages = analysis.languages  # (version 6: translations made by the authors)
    if any(language.same_language(c, dest_lang) for c in languages) and not translate_anyway:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(languages, dest_lang)))
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, languages), engine="tyrano",
                           actions=["choose_language", "translate_anyway"])
    if analysis.unreadable:
        log("  ! %d scenario files are not readable and stay as they are: %s" % (
            len(analysis.unreadable), ", ".join(analysis.unreadable[:3])))
    prefix = os.path.relpath(root, base).replace(os.sep, "/")
    entries = [{"path": p if prefix == "." else prefix + "/" + p, "format": "tyrano"} for p, _ in analysis.files]
    page = _page_entry(root, base, analysis.settings["kept"] + analysis.on_page, analysis.settings["names"])
    if page:
        entries.append(page)
    log("  Files with texts to translate: %d" % len(entries))
    if analysis.settings["kept"]:
        log("  Names that stay in the original because the game's scripts look them up: %s" % ", ".join(
            analysis.settings["kept"][:5]))
    if analysis.on_page and page:
        log("  Texts written in the game's code: %d. They are translated when they appear on the screen"
            % len(analysis.on_page))
    elif analysis.on_page:
        log("  Sentences written in the game's scripts, which stay in the original: %d" % len(analysis.on_page))
    if analysis.cuts:
        log("  The game's settings make it break the lines at any letter: some words may be cut in two")
    for name, letters in adapter_tyrano.lacking(root, typical_letters(dest_lang)).items():
        log("  The game's font %s lacks some letters (%s): the game shows them with another font" % (name, letters))
    profile = _read_profile(existing) if existing else {}
    _put_back_previous(profile, folder, entries, log)
    name = profile.get("name") or name_for_folder(folder)
    profile = dict({"name": name}, **profile)
    profile.update({"game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "tyrano",
                    "source_language": origin, "target_language": dest_lang, "backend": backend, "file": entries,
                    "tyrano": analysis.settings})
    for key in ("game_engine", "texts_left_in"):  # (of the generic search)
        profile.pop(key, None)
    # (not for the other texts of the page: they are shown whole, or they are of a plugin and may never appear)
    if analysis.unreadable or analysis.in_code or analysis.on_page and not page:
        profile["texts_left_in"] = "files" if analysis.unreadable else "code"
    path = existing or os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    return path, outcome


def _table_letters(tables, origin):
    """Accented Latin letters of the official translations in the CSV tables (the columns of the other languages)."""
    letters = set()
    for f in tables.values():
        source = f.source(origin)[0]
        for i in f.languages:
            if i != source:
                letters |= {c for _, t in f.texts(i) for c in t if adapter_gamemaker._accented_latin(c)}
    return "".join(sorted(letters))


def _json_entries(folder, found, sources, log, dest_lang=None):
    """Game profile entries for the original language's JSON localization files, with what can be learned from the
    game and from its official translations in the same folder:
    - writing conventions (line breaks, paragraph start symbol) and use of capitals (lowercase games with capitals
      as font icons, e.g. Forager: 'EP', 'H');
    - the space of each text (longest line and number of lines of the versions that use the same font);
    - the official translations to show the local translator as a reference;
    - if the game loads all the files in the folder by itself (e.g. 'local/*.json'), the translation becomes a new
      language (local/italian.json) and the original stays as it is."""
    entries = []
    read_file = adapter_gamemaker._read_json
    data_win, mapping = None, None
    win_path = adapter_gamemaker.data_file(folder)
    try:
        if win_path:
            data_win = gamemaker.read_file(win_path)
            maps = gamemaker.font_sprite_maps(os.path.dirname(win_path), data_win)
            mapping = max((m for _, m in maps), key=len) if maps else None
    except (gamemaker.GameMakerError, OSError, ValueError, IndexError, struct.error):
        data_win = data_win if isinstance(data_win, bytes) else None
    for rel in sources:
        # from the original (backup), not from the file already translated by a previous version
        data = adapter_gamemaker.read_original(os.path.join(folder, *rel.split("/")), read_file)
        others = []  # (code, relative path, data) of the official translations of the same file
        for other in found:
            if other not in sources and adapter_gamemaker.family(other) == adapter_gamemaker.family(rel):
                try:
                    others.append((found[other], other,
                                  adapter_gamemaker.read_original(os.path.join(folder, *other.split("/")), read_file)))
                except (OSError, ValueError):
                    continue
        # the texts by key (also inside sections: 'menu._play'), here and in the official translations
        flat, other_flat = adapter_gamemaker.flatten(data), [adapter_gamemaker.flatten(d) for _, _, d in others]
        conventions = adapter_gamemaker.markup(flat, other_flat)
        texts = [v for v in flat.values() if adapter_gamemaker.localization_text(v)]
        style = adapter_gamemaker.caps_style(texts)
        codes = adapter_gamemaker.uppercase_codes(texts, mapping, conventions["bullet"]) \
            if style == "lowercase" else []
        dedicated = adapter_gamemaker.dedicated_fonts(data_win, [c for c, _, _ in others]) if data_win else set()
        same_font = [p for (c, _, _), p in zip(others, other_flat) if c.split("-")[0] not in dedicated]
        entry = {"path": rel, "format": "json", "localization": True,
                "include": adapter_gamemaker.json_patterns(data), "exclude": [],
                "line_break": conventions["line_break"], "bullet": conventions["bullet"],
                "capitals": style, "codes": codes, "references": {c: r for c, r, _ in others},
                "limits": adapter_gamemaker.line_limits(flat, same_font, conventions["line_break"])
                if conventions["line_break"] else {}}
        rel_folder = os.path.dirname(rel)
        relative_to_game = os.path.relpath(os.path.join(folder, *rel_folder.split("/")),
                                            os.path.dirname(win_path)).replace(os.sep, "/") if win_path else ""
        if dest_lang and rel_folder and data_win and not relative_to_game.startswith("..") and \
                gamemaker.folder_mask(os.path.dirname(win_path), relative_to_game,
                                            os.path.splitext(rel)[1], data_win):
            name = adapter_gamemaker.new_language_name(dest_lang, os.path.join(folder, *rel_folder.split("/")),
                                                       os.path.splitext(rel)[1])
            if name:
                entry["new_language"] = rel_folder + "/" + name
        entries.append(entry)
        mentioned = []
        if conventions["line_break"]:
            mentioned.append("'%s' = line break" % conventions["line_break"])
        if conventions["bullet"]:
            mentioned.append("'%s' = symbol at the beginning of a paragraph" % conventions["bullet"])
        if mentioned:
            log("  Game conventions in %s: %s (followed in the translation)" % (rel, ", ".join(mentioned)))
        if style == "lowercase":
            log("  The game writes in lowercase%s: the translation does the same" % (
                " and uses capital letters as icons (%s, protected in the translation)" % ", ".join(codes)
                if codes else ""))
        if mapping:
            log("  Game bitmap font: %d characters (the letters it lacks are adapted)" % len(mapping))
        if entry.get("new_language"):
            log("  The game automatically loads the languages in %s/: the translation becomes a new language (%s), "
                "while the original remains unchanged" % (rel_folder, entry["new_language"]))
    return entries


def folder_languages(folder, relative):
    """The names (without extension) of the language files of the same family as 'relative' (e.g. english,
    french...): they are the values the game saves as the chosen language."""
    family = adapter_gamemaker.family(relative)
    names = {os.path.splitext(os.path.basename(r))[0] for r in adapter_gamemaker.language_json_files(folder)
            if adapter_gamemaker.family(r) == family}
    return names | {os.path.splitext(os.path.basename(relative))[0]}


def _accept_updates(existing, backend, log):
    """Before looking for the texts of a game already translated: its files that an update has changed since then are
    the new originals, so also their new texts are found (see adapter_gamemaker.read_original)."""
    if existing and not trial.running():
        try:
            project = Project(existing, log, test=(backend == "fake"))
        except (OSError, RuntimeError, ValueError) as e:  # (a damaged file: this translation may not need it)
            log("  ! %s" % e)
            return
        project.accept_updates()


def _put_back_excluded(folder, rel_paths, log):
    """Puts back the original of the files that a previous game profile had translated and that must not be
    translated now (e.g. the official translations translated by mistake by the experimental mode)."""
    if trial.running():
        return
    for rel in rel_paths:
        path = os.path.join(folder, *rel.split("/"))
        if not read_info(path):
            continue
        try:
            is_open = system.game_open(folder)
        except system.SysError:
            is_open = True
        if is_open or not restore_file(path, lambda _m: None):
            log("  ! %s had been translated before but must not be translated: use 'Restore originals' (with the game "
                "closed)" % rel)
        else:
            log("  %s had been translated before but must not be translated: original put back" % rel)


def _put_back_languages(existing, folder, rel_paths, backend, log):
    """Puts back the files with all the languages (see json_languages) that an older version translated in every
    language: the official translation is in them."""
    profile = _read_profile(existing) if existing and not trial.running() else {}
    wrong = [f["path"] for f in profile.get("file", []) if f["path"] in rel_paths and not f.get("language")]
    if not wrong:
        return
    profile["file"] = [f for f in profile["file"] if f["path"] not in wrong]
    scan.save_json(existing, profile)
    if not archive.containers({"file": [{"path": p} for p in wrong]}):
        _put_back_excluded(folder, wrong, log)
    elif archive.containers(profile):  # (the archive is written again without them)
        Project(existing, log, test=(backend == "fake")).apply()
    else:
        _put_back_excluded(folder, [archive.split(wrong[0])[0]], log)


def _texts_by_place(folder, rel):
    """{position: text} of a JSON or key=text file (from the original)."""
    path = os.path.join(folder, *rel.split("/"))
    try:
        if rel.lower().endswith(scan.PAIRS_FORMATS):
            return dict(adapter_gamemaker.read_original(path, adapter_lines.read_file).texts())
        return {p: v for p, _, v in adapter_webjson.leaves(
            adapter_gamemaker.read_original(path, adapter_gamemaker._read_json))}
    except (OSError, ValueError):
        return {}


def _is_translation(folder, rel, originals, keep_lang):
    """True if the texts of a file are not in the original language. originals: the same file in that language, for the
    short ones ("Nouvelle partie", "Options"), whose few words do not tell the language: most of them are different."""
    texts = _texts_by_place(folder, rel)
    readable = [v for v in texts.values() if is_readable_text(v)][:3000]
    if not readable:
        return False
    detected, reason = language.detect(readable)
    if not language.same_language(detected, keep_lang):
        return True
    if reason.startswith("common") or len(readable) >= scan.STRINGS_THRESHOLD:
        return False
    for original in originals:
        theirs = _texts_by_place(folder, original)
        pairs = [(v, theirs[p]) for p, v in texts.items() if p in theirs and is_readable_text(v)]
        if pairs and 2 * sum(a != b for a, b in pairs) > len(pairs):
            return True
    return False


def _says_nothing(folder, c, candidates, keep_lang, dest_lang):
    """True for a file named after a language that does not mean that the game has it: its texts are in the original
    language (nations/italian.xml), or too few in a game with other texts (credits/it.xml)."""
    if not c["path"].lower().endswith(scan.SHORT_FORMATS) or c.get("reference"):
        return False
    if not scan.above_threshold(c) and any(
            scan.above_threshold(x) for x in candidates if x.get("family") != c["family"]):
        return True
    readable = [v for v in _texts_by_place(folder, c["path"]).values() if is_readable_text(v)][:3000]
    return not language.same_language(dest_lang, keep_lang) and \
        language.detect(readable) == (keep_lang, "common words (high reliability)")


def _a_small_part(families, target_files):
    """True if the game has the target language only in files such as help/it.xml, while its other language files, with
    many more texts, do not have it. families: {family: [(candidate, language)]}."""
    here = elsewhere = 0
    for items in families.values():
        theirs = [c for c, _ in items if c["path"] in target_files]
        if any(not c["path"].lower().endswith(scan.SHORT_FORMATS) or c.get("reference") for c in theirs):
            return False
        if theirs:
            here += max(c["readable_strings"] for c in theirs)
        else:
            elsewhere += max((c["readable_strings"] for c, _ in items
                              if c.get("localization") or c.get("format") == "lines"), default=0)
    return 0 < here < scan.VISIBLE_SHARE * elsewhere


def _original_language_only(candidates, folder, origin, dest_lang, log):
    """Among identical files in several languages (same family: local/{L}.json, lang/{L}/ui.json) keeps only those of
    the original language: the others are the game's official translations and must not be translated.
    The same for the texts of a file with all the languages (see scan.choose_language).
    Returns (candidates to keep, removed paths, files in the target language)."""
    before = {c["path"] for c in candidates}
    candidates, present = scan.choose_language(candidates, origin, dest_lang, log)
    for c in candidates:  # (as for the CSV tables: see _prepare)
        if c.get("fields"):
            c["languages"] = [present] if present else []
    families = {}
    for c in candidates:
        code, family = scan.language_of(c)
        if code:
            families.setdefault(family, []).append((c, code))
    base = (origin or "auto").split("-")[0].lower()
    remove, in_target = before - {c["path"] for c in candidates}, {}
    for fam, items in sorted(families.items()):
        languages = {code.split("-")[0] for _, code in items}
        if len(languages) < 2:
            continue
        keep_lang = "en" if base == "auto" else base
        theirs = [c for c, code in items if dest_lang and language.same_language(code, dest_lang)
                  and not _says_nothing(folder, c, candidates, keep_lang, dest_lang)]
        kept_items = [c for c, code in items if code.split("-")[0] == keep_lang]
        # (the files of a folder for each language count together: locales/{L}/menu.json, locales/{L}/story.json)
        group = in_target.setdefault(fam.split("{L}")[0], ([], [], []))
        group[0].extend(c["path"] for c in theirs)
        for files, amounts in zip((theirs, kept_items or [c for c, _ in items]), group[1:]):
            amounts.append(max((c["readable_strings"] for c in files), default=0))
        if not kept_items:
            continue
        if base == "auto":  # an English much smaller than the other files is not necessarily the original language
            largest = max(c.get("readable_strings", 0) for c, _ in items)
            if max(c.get("readable_strings", 0) for c in kept_items) < 0.8 * largest:
                continue
        dropped = []
        for c, code in items:
            if code.split("-")[0] == keep_lang:
                continue
            if not _is_translation(folder, c["path"], [x["path"] for x in kept_items], keep_lang):
                continue  # the texts are not in another language: it is not a translation, it stays
            dropped.append(c["path"])
        if dropped:
            remove.update(dropped)
            log("  Files per language (%s): I only translate the ones in %s; the other %d are the game's official "
                "translations" % (fam, language.label(keep_lang), len(dropped)))
    target_files = [path for paths, theirs, original in in_target.values()  # (not a translation just begun)
                    if sum(theirs) >= json_languages.FULL * sum(original) for path in paths]
    if _a_small_part(families, set(target_files)):
        target_files = []
    return [c for c in candidates if c["path"] not in remove], remove, target_files


def has_anticheat(outcome):
    return any(r["section"] == "AntiCheat" for r in outcome["results"])


def _read_profile(path):
    with open(path, encoding="utf-8") as f:
        return legacy.load(f)


def _language_name(code):
    """'French (fr)' for a code of the text tables ('fr', 'zh-cn', 'pt-br'); the code itself if unknown."""
    return language.known_label(code)


def _crc_state(bundle_path):
    """adapter_unity_loc.bundle_crc, but also looking at the catalog's original: after the first translation the
    catalog.json in the game is the one written by PatchSmith (CRC already 0, "unlocked"), but the game profile entry
    must keep naming it. Without this, a new "Analyze and translate" would remove it from the game profile: "Reapply"
    after the game put back its files (Steam verification) would rewrite the bundle with the CRC back in the catalog,
    and the game would no longer load it."""
    state, catalog = adapter_unity_loc.bundle_crc(bundle_path)
    if state == "unlocked" and catalog and os.path.isfile(catalog + BACKUP_SUFFIX):
        if adapter_unity_loc.bundle_crc(bundle_path, read_from=catalog + BACKUP_SUFFIX)[0] == "checked":
            state = "checked"
    return state, catalog


def _table_entries(folder, all_items, code, log):
    """Game profile entries to rewrite the text table bundles of this language (all_items: those of all of them, see
    adapter_unity_loc.table_bundles), or "binary" / "crc" if the Addressables catalog checks their fingerprint and it
    cannot be removed."""
    entries = []
    for rel, only in adapter_unity_loc.bundles_of(all_items, code):
        entry = {"path": rel, "format": "unity-tables"}
        if only:  # (up to 0.17.0 the tables of every language in the bundle were translated)
            entry["language"] = only
        state, catalog = _crc_state(os.path.join(folder, *rel.split("/")))
        if state == "binary":
            log("  The game lists its bundles in a binary catalog (catalog.bin) where I can't reliably find %s: I'm "
                "not changing the text tables." % rel.split("/")[-1])
            return "binary"
        if state == "checked":
            entry["catalog"] = os.path.relpath(catalog, folder).replace(os.sep, "/")
            log(DETAIL + "  The game's catalog checks the CRC of %s: I remove it only for this file (%s with backup, "
                         "'Restore originals' puts it back)" % (rel.split("/")[-1], os.path.basename(catalog)))
        elif state == "unknown" and adapter_unity_loc.checked_crc(os.path.join(folder, *rel.split("/"))):
            log("  The game checks the hashes of its bundles and I can't find the one for %s in the catalog: I can't "
                "modify the text tables." % rel.split("/")[-1])
            return "crc"
        entries.append(entry)
    return entries


def _mono_tables(folder, origin, dest_lang, log, translate_anyway=False):
    """Unity Mono games with Unity Localization: besides XUnity, the text tables inside their bundles are translated.
    It is needed for the texts XUnity cannot replace, like dialogues animated letter by letter (Febucci's Text
    Animator, e.g. Big Dig: XUnity sees the sentence in pieces and the game puts the original back); this way the game
    itself gives Italian to the animation. Returns the game profile entries ([] if not possible or not needed)."""
    all_items = adapter_unity_loc.table_bundles(folder)
    if not all_items or (any(language.same_language(c, dest_lang) for c in all_items) and not translate_anyway):
        return []
    source = origin if origin and origin != language.AUTO else "en"
    code = language.best(all_items, source)
    if code is None:
        return []
    entries = _table_entries(folder, all_items, code, log)
    if isinstance(entries, str):
        log("  The text tables stay untranslated in the files: only XUnity translates them while you play.")
        return []
    log("  Unity Localization: also translating the %s text tables inside their bundle (automatic backup): this way "
        "the animated dialogues are translated too" % language.label(source))
    return entries


def _prepare_unity_tables(folder, existing, origin, dest_lang, log, translate_anyway=False):
    """Game profile for a Unity game with Unity Localization text tables (IL2CPP too): the tables in the source
    language (with "auto", English) are translated inside their bundles, recognized by their content too (see
    adapter_unity_loc.table_bundles). Returns the game profile's path, or:
    - ("official", languages): the game already has the target language (translate_anyway=True: it is translated
      anyway, in place of the source language);
    - "crc": the catalog checks the bundles' fingerprint and it cannot be removed for the bundle to translate;
    - "binary": the catalog is catalog.bin (it is unknown whether it checks the fingerprint);
    - ("language", languages): there are tables, but not in the source language;
    - None: the game does not use Unity Localization.
    If the catalog (catalog.json) checks the fingerprint of a bundle to translate, the game profile entry also has
    "catalog": Project sets that bundle's CRC to 0 there before rewriting it (with backup, see
    Project._remove_crc)."""
    all_items = adapter_unity_loc.table_bundles(folder)
    if not all_items:
        return None
    if any(language.same_language(c, dest_lang) for c in all_items) and not translate_anyway:
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(language.best(all_items, dest_lang)))
        return "official", sorted(all_items)
    source = origin if origin and origin != language.AUTO else "en"
    code = language.best(all_items, source)
    if code is None:
        log("  Unity Localization: text tables in %s, but not in %s." % (", ".join(sorted(all_items)),
                                                                            language.label(source)))
        return "language", sorted(all_items)
    entries = _table_entries(folder, all_items, code, log)
    if isinstance(entries, str):
        return entries
    log("  Unity Localization: text tables in %d languages (%s); translating the %s one (%s) inside its bundle "
        "(automatic backup), without mods" % (len(all_items), ", ".join(sorted(all_items)), language.label(source),
                                            ", ".join(r.split("/")[-1] for r in all_items[code])))
    if existing:
        profile = _read_profile(existing)
        profile.update({"engine": "unity-localization", "source_language": origin, "target_language": dest_lang,
                        "file": entries, "game_folder": os.path.abspath(folder).replace(os.sep, "/")})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
                   "engine": "unity-localization", "source_language": origin, "target_language": dest_lang,
                   "backend": "local", "file": entries}
        path = os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    log("== 2/3 Unity Localization: I will translate the text tables (in the game, please leave %s selected)"
        % (language.endonym(source) or language.label(source)))
    return path


def _table_texts(folder, origin):
    """The texts of the Unity Localization tables in the original language, or of all of them if it is not there. None
    without tables, or if they can't be read."""
    all_items = adapter_unity_loc.table_bundles(folder)
    code = language.best(all_items, origin if origin and origin != language.AUTO else "en")
    texts = set()
    for rel, only in adapter_unity_loc.bundles_of(all_items, code) if code else dict.fromkeys(
            (p, None) for paths in all_items.values() for p in paths):
        try:
            table = adapter_unity_loc.TablesFile(untranslated(os.path.join(folder, *rel.split("/"))), only)
            texts.update(t for _, t in table.texts())
        except (OSError, ValueError, IndexError, struct.error):  # (whoever translates it says what is wrong)
            return None
    return texts if all_items else None


def _many_beside_tables(folder, origin, known, log):
    """True if the game's files have many sentences that are not in its tables (known: the texts of these). Only the
    sentences count: the names of the engine's own objects are hundreds in every game. With as many texts as a whole
    game in the tables, a few sentences outside are those that the game doesn't show."""
    log("  Looking for other texts in the game's files, outside its language tables...")
    source = origin if origin and origin != language.AUTO else "en"
    texts = adapter_unity.extract_texts(folder, adapter_unity.analyze(folder), source, lambda m: None)
    known = {t.strip() for t in known}
    enough = MIN_BESIDE if len(known) < WHOLE_GAME else max(WHOLE_GAME, len(known) // 4)
    return sum(adapter_rpgmaker.is_sentence(t) and t.strip() not in known for t in texts) >= enough


def _xunity_fits(folder):
    """True if XUnity can be added to a game whose tables can be translated without it: BepInEx can start there, and
    there are no mods of others."""
    return adapter_unity.xunity_can_start(folder) and (
        adapter_unity.manifest_present(folder) or not adapter_unity.analyze(folder)["conflicts"])


def _note_beside_tables(profile, beside):
    """In the game profile, whether many texts of the game stay in the original language (_many_beside_tables), because
    XUnity can't start in it."""
    profile.pop("texts_left_in", None)
    if beside:
        profile["texts_left_in"] = "unity"


def _writes_in_game(folder, dest_lang, log):
    """True if the texts of this language need PatchSmith's plugin in the game (adapter_unity.needs_writing) and
    BepInEx, which loads it, can start there: then BepInEx and XUnity are installed also in a game whose own tables
    have all the texts. If it can't, says how the texts will look."""
    if not adapter_unity.needs_writing(dest_lang):
        return False
    problem = adapter_unity.writing_problem(adapter_unity.analyze(folder))
    if problem:
        log("  ! %s (%s)" % (adapter_unity.writing_note(dest_lang), problem))
        return False
    log("  %s: BepInEx and XUnity.AutoTranslator are needed too, to write the texts as they are read"
        % language.label(dest_lang))
    return True


def _drawn_by_xunity(folder, name, path, dest_lang, log):
    """For a game whose own tables can be translated without mods (path: a file with them; name: of the game profile):
    None if its fonts have the alphabet of the language or it is not known; otherwise True if XUnity can be added to
    the game, to draw those letters with a font of Windows, False if no text could be shown."""
    if adapter_renpy.draws(ASCII, dest_lang):
        return None
    try:  # (the same reading, kept in the same file, of Project._tmp_chars)
        chars = font_unity.allowed_chars(font_unity.bundle_data(folder, path), log, cache=data_folder(
            "memory", "%s.unity" % name, "font.json"))[0]
    except Exception:  # noqa: BLE001 - as there: an odd file must not stop the translation
        return None
    if adapter_renpy.draws(chars, dest_lang):
        return None
    if not (_xunity_fits(folder) and adapter_unity.fallback_font(folder, dest_lang)):
        return False
    log("  The game's fonts don't have the letters of this language (%s): BepInEx and XUnity.AutoTranslator are needed "
        "too, to draw them with a font of Windows" % language.label(dest_lang))
    return True


def _prepare_unity_assets(folder, existing, origin, dest_lang, log, translate_anyway=False):
    """Game profile for a Unity IL2CPP game with its own text tables in the game's data (see adapter_unity_assets):
    the source language (with "auto", English) is translated there, without mods. Returns:
    - the game profile's path;
    - ("official", languages): the game already has the target language;
    - ("fonts", []): the game can't show the letters of the target language (see _drawn_by_xunity);
    - a list of game profile entries: the tables are, or could be, only a part of the game's texts (see
      adapter_unity.whole_game_tables), so they are translated together with BepInEx and XUnity;
    - None: no tables, or with very few texts (XUnity does it all)."""
    from . import language_unity
    source = origin if origin and origin != language.AUTO else "en"
    found, languages = adapter_unity_assets.find(language_unity.data_folder(folder), source, untranslated)
    texts = {t for _, f in found for _, t in f.texts()}
    if len(texts) < adapter_unity_assets.MIN_TEXTS:
        return None
    whole = adapter_unity.whole_game_tables(folder, len(texts))
    dest = adapter_unity_assets.has_language(languages, dest_lang)
    if dest and not translate_anyway:
        if not whole:
            return None
        log("The game already has a translation in %s: simply select it from the game's language menu."
            % language.known_label(dest))
        return "official", sorted(languages)
    beside = whole and _many_beside_tables(folder, origin, texts, log)
    whole = whole and not (beside and _xunity_fits(folder))
    entries = [{"path": os.path.relpath(p, folder).replace(os.sep, "/"), "format": "unity-assets",
                "language": source} for p, _ in found]
    profile = _read_profile(existing) if existing else {"name": name_for_folder(folder), "backend": "local"}
    mods = not whole or _writes_in_game(folder, dest_lang, log) or _drawn_by_xunity(
        folder, profile["name"], entries[0]["path"], dest_lang, log)
    if mods is False:
        return "fonts", []
    if mods:
        log("  The game has some text tables of its own: also translating the %s ones, %d texts, inside %s (automatic "
            "backup)" % (language.label(source), len(texts), ", ".join(e["path"].split("/")[-1] for e in entries)))
        return entries
    log("  The game has text tables of its own in %d languages (%s): translating the %s one, %d texts, inside %s "
        "(automatic backup), without mods" % (len(languages), ", ".join(sorted(languages)), language.label(source),
                                              len(texts), ", ".join(e["path"].split("/")[-1] for e in entries)))
    if adapter_unity.manifest_present(folder) and not trial.running():  # translated while playing by an earlier
        # version: no longer needed
        adapter_unity.uninstall(folder, profile["name"], log)
    profile.update({"engine": "unity-localization", "source_language": origin, "target_language": dest_lang,
                    "file": entries, "game_folder": os.path.abspath(folder).replace(os.sep, "/")})
    profile.pop("live", None)
    _note_beside_tables(profile, beside)
    path = existing or os.path.join(profiles_folder(), profile["name"] + ".json")
    scan.save_json(path, profile)
    log("== 2/3 Unity: I will translate the game's text tables (in the game, please leave %s selected)"
        % (language.endonym(source) or language.label(source)))
    return path


def _prepare_unity(folder, existing, origin, dest_lang, outcome, log, backend="google", translate_anyway=False):
    """Game profile for a Unity game: the translation happens inside the game with XUnity.AutoTranslator; for IL2CPP
    games with Unity Localization the text tables inside the bundles are translated.

    The game profile keeps the chosen translator (backend: the translator started by the game uses it too) and who
    translates the new sentences while the game is played (live, see LIVE_CHOICES): so "Reapply" and the
    command line redo the same thing even after "Restore originals"."""
    entries = None
    if unity_engine(outcome) == "il2cpp":
        root = adapter_unity.find_root(folder) or folder
        profile_path = existing or find_profile(root)
        before = _read_profile(profile_path) if profile_path else None
        tables = _prepare_unity_tables(root, profile_path, origin, dest_lang, log, translate_anyway)
        known = _table_texts(root, origin)
        starts = known is not None and len(known) < WHOLE_GAME and adapter_unity.xunity_can_start(root)
        beside = False  # many texts of the game are not in the tables
        if known is not None and isinstance(tables, str) and not starts:
            try:
                beside = _many_beside_tables(root, origin, known, log)
            except BaseException:  # ("Stop") a game translated with XUnity too must not become one without it
                if before:
                    scan.save_json(profile_path, before)
                raise
            starts = beside and _xunity_fits(root)
        if starts and (tables in ("crc", "binary") or isinstance(tables, tuple) and tables[0] == "language"):
            log("  Those tables have only %d texts, not those of the whole game: they stay as they are"
                % len(known))
            tables = None
        if isinstance(tables, tuple) and tables[0] == "official":
            return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, tables[1]), engine="unity-localization",
                                actions=["choose_language", "translate_anyway"])
        if tables == "crc":
            return None, _mark(outcome, "NOT_SUPPORTED", REASON_CRC, engine="unity-localization",
                                actions=["create_report"])
        if tables == "binary":
            return None, _mark(outcome, "NOT_SUPPORTED", REASON_BINARY_CATALOG, engine="unity-localization",
                                actions=["create_report"])
        if isinstance(tables, tuple):  # tables, but not in the source language
            source = origin if origin and origin != language.AUTO else "en"
            return None, _mark(outcome, "NOT_SUPPORTED", REASON_TABLES_WITHOUT_SOURCE % (
                language.label(source), ", ".join(dict.fromkeys(_language_name(c) for c in tables[1]))),
                engine="unity-localization", actions=["create_report"])
        own = None
        try:
            if not tables:
                own = _prepare_unity_assets(root, existing or find_profile(root), origin, dest_lang, log,
                                            translate_anyway)
            else:
                mods = starts or _writes_in_game(root, dest_lang, log) or _drawn_by_xunity(
                    root, _read_profile(tables)["name"], _read_profile(tables)["file"][0]["path"], dest_lang, log)
            if tables and mods is False:  # the game profile goes back as it was
                if before:
                    scan.save_json(profile_path, before)
                else:
                    os.remove(tables)
                own = "fonts", []
            elif tables and mods:
                existing, entries = tables, _read_profile(tables)["file"]
                if starts:
                    log("  Those tables have only %d texts, not those of the whole game: BepInEx and "
                        "XUnity.AutoTranslator translate the others inside the game" % len(known))
            elif tables:
                profile = _read_profile(tables)
                if adapter_unity.manifest_present(root) and not trial.running():  # translated before into a language
                    # that needed it
                    adapter_unity.uninstall(root, profile["name"], log)
                _note_beside_tables(profile, beside)
                scan.save_json(tables, profile)
                return tables, outcome
        except adapter_unity.UnityError as e:  # the game is open, or its files are not as PatchSmith left them
            log("  ! %s" % e)
            return None, _mark(outcome, "GAME_OPEN" if e.code == "GAME_OPEN" else "ERROR", str(e), engine="unity",
                                actions=["close_game"] if e.code == "GAME_OPEN" else ["create_report"])
        if own == ("fonts", []):
            return _refuse_alphabet(root, dest_lang, outcome, "unity-localization", log)
        if isinstance(own, tuple):
            return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, own[1]), engine="unity-localization",
                                actions=["choose_language", "translate_anyway"])
        if isinstance(own, list):
            entries = own
        elif own:
            return own, outcome
        info = adapter_unity.analyze(root)
        if info["architecture"] != "x64":
            log("32-bit Unity IL2CPP game without Unity Localization tables: not supported yet.")
            return None, _mark(outcome, "NOT_SUPPORTED", REASON_IL2CPP, engine="unity", actions=["create_report"])
        problem = adapter_unity.il2cpp_problem(info)
        if problem:  # e.g. a Unity too new for BepInEx 6: it would install, but it could not start in the game
            installed = adapter_unity.manifest_present(root)
            reason = adapter_unity.REASON_BEPINEX6 % (problem, adapter_unity.RESTORE_BEPINEX6 if installed else "")
            log("  " + reason)
            return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="unity",
                               actions=(["restore"] if installed else []) + ["create_report"])
        log("  Unity IL2CPP without Unity Localization tables: BepInEx 6 and XUnity.AutoTranslator translate the texts "
            "inside the game")
    root = adapter_unity.find_root(folder)
    if not root:
        log("I can't find the Unity game executable (the .exe file with the _Data folder next to it).")
        return None, _mark(outcome, "WRONG_FOLDER", "I can't find the Unity game executable (the .exe file with "
                                                          "the folder next to it that ends with _Data). Please choose "
                                                          "the folder where the executable is located.",
                            engine="unity")
    if _normalize(root) != _normalize(folder):
        log("Game folder: %s" % root)
        folder = root
        existing = existing or find_profile(folder)
    if existing:
        profile = _read_profile(existing)
        if profile.get("engine") != "unity" and profile.get("file") and not entries:
            log("  (The profile also included text file translations: with Unity, translations are only done within "
                "the game)")
        profile.update({"engine": "unity", "source_language": origin, "target_language": dest_lang,
                        "game_folder": os.path.abspath(folder).replace(os.sep, "/"), "backend": backend})
        if profile.get("live") not in LIVE_CHOICES:
            profile["live"] = "service"
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
                   "engine": "unity", "source_language": origin, "target_language": dest_lang,
                   "backend": backend, "live": "service", "file": []}
        path = os.path.join(profiles_folder(), name + ".json")
    profile["file"] = entries or _mono_tables(folder, origin, dest_lang, log, translate_anyway)
    profile.pop("texts_left_in", None)
    scan.save_json(path, profile)
    log("== 2/3 Unity: The text will be translated within the game by XUnity.AutoTranslator (with BepInEx)")
    return path, outcome


def _merge(old, new, log):
    """Adds the new files to the existing game profile, and to the files it already has the keys and the fields that
    came with an update of the game; removes the files the game no longer has."""
    folder = old["game_folder"]
    # (a language file that an update has made a data file keeps its old keys: as a language file, the single words of
    # the new ones would be translated too, and they can be names that the game uses)
    keys = {(f["path"], bool(f.get("localization"))): f["include"] for f in new["file"] if "include" in f}
    # (0.7.1 translated a story as any other data, and the data that name their own objects as a language file)
    others = {f["path"]: f for f in new["file"] if f.get("ink") or f.get("names_inside")}
    # (before 0.17.0 a file with all the languages was translated in every one of them, and a language file with a list
    # inside as any other data)
    recognized = {f["path"]: f for f in new["file"] if f.get("format") == "json" and (
        f.get("language") or f.get("localization"))}
    # (nor did it know the fields with the game's formulas)
    formulas = {f["path"]: {p for p in f.get("exclude", ()) if not adapter_webjson.technical_key(p)}
                for f in new["file"] if f.get("format", "json") == "json" and not f.get("localization")}
    names = {f["path"]: f["keep"] for f in new["file"] if f.get("keep")}
    kept_items, fields = [], 0
    for f in old["file"]:
        f = others[f["path"]] if f["path"] in others and (f.get("localization") or not f.get("names_inside")) else f
        now = recognized.get(f["path"])
        if now and (now.get("language") != f.get("language") or not f.get("localization") and now.get("localization")):
            by_hand = {p for p in f.get("exclude", ()) if f.get("localization") or not adapter_webjson.technical_key(p)}
            f = dict(now, include=[p for p in now["include"] if p not in by_hand],
                     exclude=[p for p in now["include"] if p in by_hand])
        wrong = formulas.get(f["path"], set()) & set(f.get("include", ()))
        if wrong:
            f = dict(f, include=[p for p in f["include"] if p not in wrong],
                     exclude=f.get("exclude", []) + sorted(wrong))
        if f["path"] in names:
            f = dict(f, keep=names[f["path"]])
        if archive.exists(folder, f["path"]):
            if "include" in f:  # (not those moved to "exclude" by hand)
                known = {*f["include"], *f.get("exclude", ())}
                more = [k for k in keys.get((f["path"], bool(f.get("localization"))), ()) if k not in known]
                f = dict(f, include=f["include"] + more)
                fields += 0 if f.get("localization") else len(more)
            kept_items.append(f)
        else:
            log("  - %s no longer exists in the game: removed from profile" % f["path"])
    if fields:
        log("  New texts in the files already translated (kinds of data: %d)" % fields)
    present = {f["path"] for f in kept_items}
    added = [f for f in new["file"] if f["path"] not in present]
    old["file"] = kept_items + added
    for key in ("source_language", "target_language", "backend"):
        old[key] = new[key]
    return old, added


def prepare(folder, origin="auto", dest_lang=None, backend="google", log=print, force=False, regenerate=False,
            translate_anyway=False, consent=False, any_folder=False):
    """Detects the engine, finds the texts and creates/updates the game profile. Returns (profile_path, outcome)."""
    path, outcome = _prepare(folder, origin, dest_lang, backend, log, force, regenerate, translate_anyway,
                               consent, any_folder)
    if path:
        _names_in_profile(path, log)
        _profile_identity(path)
        carry_fixes(_read_profile(path), log)
    if translate_anyway and path and not trial.running():
        # machine translation wanted (and possible): if we had set the official language I put it back as it was,
        # otherwise the game would stay on the official language and the installed translation would not be seen. If
        # there is nothing to translate the official language stays.
        with open(path, encoding="utf-8") as f:
            registered = legacy.load(f).get("game_folder")
        for d in dict.fromkeys(os.path.abspath(x) for x in (folder, registered) if x):
            if official_language.is_set(d) and official_language.restore(d, log):
                log("  Automatic translation replaces the original game language.")
    return path, outcome


def _names_in_profile(path, log):
    """The game's names not to translate (studio and title: see names.py) in the game profile,
    profile["do_not_translate"], together with those already there (added by hand too). Project protects them like the
    game's codes. The names found also stay in profile["found_names"]: a name found once and then removed by hand from
    "do_not_translate" (for example a title you want translated) does not come back."""
    try:
        profile = _read_profile(path)
        found = names.names_of_game(profile["game_folder"])
        # RPG Maker: the characters of the game, too
        found += [v for n in (profile.get("rpgmaker") or {}).get("names", []) for v in names._variants(n)
                  if v not in found]
    except (OSError, ValueError, KeyError, TypeError):
        return
    already = [n for n in profile.get("do_not_translate") or [] if isinstance(n, str) and n.strip()]
    seen = profile.get("found_names") if isinstance(profile.get("found_names"), list) else []
    new_items = {"do_not_translate": list(dict.fromkeys(already + [n for n in found if n not in seen])),
             "found_names": list(dict.fromkeys(seen + found))}
    if any(profile.get(k, []) != v for k, v in new_items.items()):
        profile.update(new_items)
        scan.save_json(path, profile)
    items = new_items["do_not_translate"]
    if items:
        log("  Game names kept as they are in the translation: %s" % ", ".join(items))


def _profile_identity(path):
    """The game's identity (see identity) in the game profile: used to recognize it if you move or copy it elsewhere."""
    try:
        profile = _read_profile(path)
        new_value = identity(profile["game_folder"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if profile.get("identity") != new_value:
        profile["identity"] = new_value
        scan.save_json(path, profile)


def _prepare(folder, origin, dest_lang, backend, log, force, regenerate, translate_anyway, consent, any_folder):
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise ValueError("The folder doesn't exist: %s" % folder)
    dest_lang = dest_lang or language.windows_language()
    existing = find_profile(folder)
    if existing:
        with open(existing, encoding="utf-8") as f:
            registered = legacy.load(f)["game_folder"]
        if _normalize(registered) != _normalize(folder):
            log("This game is already registered with the %s folder; I'm using that one." % registered)
            folder = registered

    log("== 1/3 Engine detection")
    outcome = detection.detect(folder)
    detection.print_summary(outcome, lambda m: log(DETAIL + "  " + m))
    is_supported, web = game_supported(outcome)
    rpg_maker = "RPG Maker MV/MZ" if "RPG Maker MV/MZ" in outcome["framework_web"] else None  # (the engine is "Web")
    log("  Engine: %s" % (rpg_maker or outcome.get("main_engine") or "not recognized"))
    if not (outcome.get("main_engine") or force or any_folder or existing and _read_profile(existing).get("file")):
        reason = chosen_folder.without_game(folder)
        if reason:
            log(reason)
            return None, _mark(outcome, "WRONG_FOLDER", reason)
    if not translate_anyway:
        # does the game already have the official translation? Then that one is used, not a machine translation
        official = official_language.detect(folder, dest_lang, outcome.get("main_engine"), log,
                                            ask=not detection.console(outcome))
        if official["present"] and trial.running():  # (it is only said: activating it changes the game)
            return None, _mark(outcome, "OFFICIAL", official_language.message(official, dest_lang)[0],
                               actions=["choose_language", "translate_anyway"])
        if official["present"]:
            log("== Official language")
            interruption.check()
            if has_anticheat(outcome) and (official.get("engine") or {}).get("kind") == "sheet":
                # a game sheet sets the language by changing the game's executables: with an anti-cheat never
                done, setting = False, [SHEET_ANTICHEAT]
            else:
                done, setting = official_language.set_(folder, official, dest_lang, log, consent)
            lines = official_language.message(official, dest_lang, setting, done)
            installed_ok = installed_translation(folder)
            if installed_ok:
                lines.append("PatchSmith's automatic translation is still installed: if the game shows it instead of "
                             "the official language, press 'Restore originals' and then 'Analyze and translate' again.")
            for line in lines:
                log("  " + line)
            outcome = dict(outcome, official_language=official, official_language_lines=lines,
                         translation_installed=installed_ok, engine_supported=bool(is_supported or web),
                         language_set=done, needs_consent=done is None)
            return None, _mark(outcome, "OFFICIAL", lines[0] if lines else "", actions=["choose_language"],
                                extra={"official_language": True, "lines": lines,
                                       "is_supported": bool(is_supported or web), "needs_consent": done is None,
                                       "is_set": done})
        for note in official["notes"]:
            log("  Note: " + note)
    # Once for every engine, before any route looks at the game's files. Only the official language comes first: it
    # adds nothing to the game, it is the game's own setting (or just the advice on where to choose it).
    if has_anticheat(outcome):
        return _refuse_anticheat(folder, outcome, log)
    _accept_updates(existing, backend, log)
    if unity_engine(outcome):
        return _prepare_unity(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway)
    if unreal_engine(outcome):
        return _prepare_unreal(folder, existing, origin, dest_lang, outcome, log, backend)
    if xna_engine(outcome):
        result = _prepare_xna(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway)
        if result is not None:
            return result
    if gamemaker_engine(outcome):
        result = _prepare_gamemaker(folder, existing, origin, dest_lang, outcome, log, backend,
                                       translate_anyway, consent)
        if result is not None:
            return result
    if godot_engine(outcome):
        path, result = _prepare_godot(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway)
        if path or result is not None:
            return path, result
    if renpy_engine(outcome):
        result = _prepare_renpy(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway)
        if result is not None:
            return result
    packed_in = None
    if outcome.get("packed") and not outcome["packed_refusal"]:  # a packed web game: its texts, in a temporary folder
        log("  The game is packed in %s: reading the files inside it" % outcome["packed"])
        packed_in = archive.workspace(folder, outcome["packed"], fresh=True)
    if not outcome.get("packed_refusal"):
        result = _prepare_tyrano(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway,
                                 packed_in) or \
            _prepare_rpgmaker(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway, packed_in)
        if result is not None:
            return result

    encrypted = detection.encrypted_container(outcome)
    if encrypted and adapter_web_live.suitable(folder):  # the texts are translated live, in the game's page
        return _prepare_web_live(folder, existing, origin, dest_lang, backend, log), outcome
    if encrypted:  # before looking for texts: the only readable ones would be others' files (e.g. a Steam emulator)
        log("  " + REASON_ENCRYPTED % encrypted)
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_ENCRYPTED % encrypted, engine="web",
                           actions=["create_report"])
    console = detection.console(outcome)
    if console:  # before looking for texts: the readable ones would be the emulator's or the port's, not the game's
        log("  " + REASON_CONSOLE % console)
        return None, _mark(outcome, "NOT_SUPPORTED", REASON_CONSOLE % console, engine="console",
                           actions=["create_report"])
    if web or not outcome.get("main_engine"):  # before looking for texts: the page of a story has the look of a menu
        pages = [p for p in outcome["web_roots"] if packed_in or "!/" not in p] or None
        story = detection.twine_page(packed_in.folder if packed_in else folder, pages)
        if story:
            log("  " + REASON_TWINE % story.split("/")[-1])
            return None, _mark(outcome, "NOT_SUPPORTED", REASON_TWINE % story.split("/")[-1], engine="web",
                               # (translated by a version that did not recognize them)
                               actions=(["restore"] if installed_translation(folder) else []) + ["create_report"])
    if not web and not _translated_files(existing):
        result = _prepare_gettext(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway)
        if result is not None:
            return result
    log("== 2/3 Searching for texts")
    engine_files, looked_up = [], set() if web else None  # looked_up: names in the data of a web game
    candidates, others = scan.scan_folder(folder, log, engine_files, looked_up)
    # translated by a version that did not recognize them: the game no longer finds its objects, so they go back
    _put_back_excluded(folder, engine_files, log)
    candidates, dropped, target_files = _original_language_only(candidates, folder, origin, dest_lang, log)
    if packed_in:
        beside = outcome["packed"] + ".unpacked/"  # (the files Electron keeps out of the archive: they are in it too)
        candidates = [c for c in candidates if not c["path"].startswith(beside)]
        inside, others_inside = scan.scan_folder(packed_in.folder, log, engine_files, looked_up)
        for kind, paths in others_inside.items():
            others.setdefault(kind, []).extend(paths)
        inside, *both = _original_language_only(inside, packed_in.folder, origin, dest_lang, log)
        candidates = sorted(inside + candidates, key=lambda c: -c["chars"])
        dropped, target_files = dropped | both[0], target_files + both[1]
    target_languages = {adapter_gamemaker.path_language(p) for p in target_files} - {None}
    # CSV tables with the target language column filled: official translation
    for c in candidates if dest_lang else ():
        full = [x for x in c.get("languages", ()) if (c.get("format") == "csv" or c.get("fields"))
                and x != c.get("language") and language.same_language(x, dest_lang)]
        if full:
            target_files.append(c["path"])
            target_languages.update(full)
    # (the pages of a packed game are those inside the archive; those of another archive are not the game's)
    pages = [p for p in outcome["web_roots"]
             if (p.startswith(outcome["packed"] + "!/") if packed_in else "!/" not in p)]
    if web and dest_lang and not translate_anyway and not target_files:  # the texts may be in the code
        where = packed_in.folder if packed_in else folder
        menu = web_languages.in_menu(where, [os.path.dirname(p) for p in pages], dest_lang)
        if menu and menu[2]:
            target_files.append(menu[1])
            target_languages.add(menu[0])
        elif menu:
            log("  ! The game's language menu has %s, but I can't tell whether its texts are there: look for it in the "
                "game's options before using this translation." % language.known_label(menu[0]))
    if target_files and not translate_anyway:
        log("The game already has a translation in %s (%s): choose it in the game's language menu."
            % (language.known_label(language.best(target_languages, dest_lang) or dest_lang),
               ", ".join(sorted(target_files)[:2])))
        _put_back_languages(existing, folder, [c["path"] for c in candidates if c.get("fields")], backend, log)
        if installed_translation(folder):
            log("  PatchSmith's automatic translation is still installed: if the game shows it instead of the official "
                "language, press 'Restore originals' and then 'Analyze and translate' again.")
        return None, _mark(outcome, "OFFICIAL", _reason_official(dest_lang, target_languages),
                            engine="web" if web else None,
                            actions=["choose_language", "translate_anyway"])
    scan.print_summary(candidates, others, lambda m: log(DETAIL + "  " + m))
    name = os.path.splitext(os.path.basename(existing))[0] if existing else name_for_folder(folder)
    # the detected engine stays in the game profile: in GameMaker and XNA the translations adapt to the font characters
    new = scan.create_profile(name, folder, candidates, origin, dest_lang, backend, pages if web else (),
                              engine=outcome.get("main_engine"), log=log)

    out_of_reach = _out_of_reach(outcome)
    chosen = {f["path"] for f in new["file"]}
    if gamemaker_engine(outcome) and existing:  # (the player has already accepted to translate these)
        force = force or bool(chosen.intersection(v.get("path") for v in _read_profile(existing).get("file", [])))
    if gamemaker_engine(outcome) and (not chosen or not force):
        result = _prepare_gamemaker_code(folder, existing, origin, dest_lang, outcome, log, backend, translate_anyway,
                                         [c["readable_strings"] for c in candidates if c["path"] in chosen], consent)
        if result is not None:
            return result
    if not new["file"]:
        log("No translatable text found using current tools.")
        for c in outcome["advice"]:
            log("  * " + c)
        return None, _mark(outcome, "NOT_SUPPORTED", _reason_no_text(outcome, folder), actions=["create_report"],
                            engine=(outcome.get("main_engine") or "").lower() or None)
    if out_of_reach and not force:
        log("  " + out_of_reach[1])
        # the readable files may still have some texts (e.g. the language files next to the archive): only on request;
        # the page alone (a menu, a manual) is not worth it
        possible = any(f.get("format") != "web-ui" for f in new["file"])
        installed = installed_translation(folder)  # made by an earlier version, or experimental
        return None, _mark(dict(outcome, experimental_possible=possible), "NOT_SUPPORTED", out_of_reach[1],
                           engine="web", actions=(["experimental"] if possible else []) +
                           (["restore"] if installed else []) + ["create_report"], extra={"left_in": out_of_reach[0]})
    if not is_supported and not force:
        log("Engine %s: Not yet supported automatically." % (outcome["main_engine"] or "not recognized"))
        for c in outcome["advice"]:
            log("  * " + c)
        log("I did find %d files containing text: you can translate them experimentally." % len(new["file"]))
        engine = outcome["main_engine"] or "not recognized"
        return None, _mark(dict(outcome, experimental_possible=True), "NOT_SUPPORTED",
                            outcome.get("no_text_reason") or
                            "The game engine (%s) is not supported automatically yet." % engine,
                            engine=(outcome.get("main_engine") or "").lower() or None,
                            actions=["experimental", "create_report"], extra={"detected_engine": engine})

    fonts = {"gamemaker": adapter_gamemaker, "xna": adapter_xna}.get(new.get("game_engine"))
    stop = _without_alphabet(folder, dest_lang, fonts.all_font_chars, outcome, new["game_engine"], log) if fonts \
        else None
    if stop:
        return stop
    earlier = [f for f in _read_profile(existing).get("file", []) if f.get("path")] if existing else []
    if existing and not regenerate:
        with open(existing, encoding="utf-8") as f:
            profile, added = _merge(legacy.load(f), new, log)
        for key in ("engine", "game_engine"):  # game profiles created before the engine stayed in the profile
            if new.get(key) and not profile.get(key):
                profile[key] = new[key]
        excluded = [f["path"] for f in profile["file"] if f["path"] in dropped]
        if excluded:
            profile["file"] = [f for f in profile["file"] if f["path"] not in dropped]
            log("  Removed from profile (official game translations): %s" % ", ".join(excluded))
            _put_back_excluded(folder, excluded, log)
        engine_data = [f["path"] for f in profile["file"] if f["path"] in engine_files]
        if engine_data:
            profile["file"] = [f for f in profile["file"] if f["path"] not in engine_files]
            log(DETAIL + "  Removed from profile (project data of the engine): %s" % ", ".join(engine_data))
        log(DETAIL + "Existing profile updated: %s (%d new files)" % (existing, len(added)))
        path = existing
    else:
        profile = new
        path = existing or os.path.join(profiles_folder(), name + ".json")
        log(DETAIL + "Profile created: %s" % path)
    before = [f["path"] for f in profile["file"]] + [f["path"] for f in earlier if f.get("format") == "gamemaker-code"]
    profile.pop("texts_left_in", None)
    if out_of_reach:  # experimental: at the end it is said that the rest of the game is not translated
        profile["texts_left_in"] = out_of_reach[0]
    if web:
        def place(rel):
            return os.path.join(packed_in.folder if packed_in and archive.split(rel) else folder, *rel.split("/"))
        unseen = web_names.protect(profile, place, looked_up, log)
        left_in = web_names.left_in(profile, place) or ("code" if unseen else None)
        if left_in in (web_names.NO_TEXTS, web_names.ONLY_LETTERS):
            reason = REASON_LETTERS if left_in == web_names.ONLY_LETTERS else \
                LEFT_IN_SMALL if scan.many_left_out(candidates) else _reason_no_text(outcome, folder)
            log("  " + reason)
            return None, _mark(outcome, "NOT_SUPPORTED", reason, engine="web",
                               # (an earlier version translated the title alone)
                               actions=(["restore"] if installed_translation(folder) else []) + ["create_report"])
        if left_in and not out_of_reach:
            profile["texts_left_in"] = left_in
    if scan.many_left_out(candidates):
        profile.setdefault("texts_left_in", "small")
    scan.save_json(path, profile)
    if gamemaker_engine(outcome):
        asked = _add_gamemaker_code(path, log, outcome, consent)
        if asked:
            if not existing:  # (as in _prepare_gamemaker)
                os.remove(path)
            return asked
        _note_unread_files(path, log)
        profile = _read_profile(path)
        now = {f["path"] for f in profile["file"]}
        _put_back_excluded(folder, [p for p in before if p not in now], log)
    for f in profile["file"]:
        kind = "interface (menu)" if f.get("format") == "web-ui" else \
            "text table (column %s)" % f.get("column") if f.get("format") == "csv" else \
            "language file" if f.get("format") == "lines" else \
            "%s (%d fields)" % ("language file" if f.get("localization") else "data", len(f.get("include", [])))
        log(DETAIL + "  - %s: %s" % (f["path"], kind))
    log("  Files with texts to translate: %d" % len(profile["file"]))
    if profile.get("game_engine"):
        log("  The translations adapt to the characters that the game's fonts are able to draw")
    return path, outcome


def _prepare_web_live(folder, existing, origin, dest_lang, backend, log):
    """Game profile of an Electron game with encrypted files but a plain preload.js (see adapter_web_live): no files
    to translate, the texts are translated while the game is played. Returns the game profile's path."""
    if existing:
        profile = _read_profile(existing)
        if profile.get("file"):  # (e.g. files of a Steam emulator translated by mistake before): no longer used
            log(DETAIL + "  Removed from profile: %s" % ", ".join(f["path"] for f in profile["file"]))
        # (the player's choice stays until the question at the end, which may not come: translator to install, Stop)
        profile.update({"engine": "web-live", "file": [], "source_language": origin, "target_language": dest_lang,
                        "backend": backend,
                        "live": profile.get("live") if profile.get("live") in LIVE_CHOICES else "service"})
        path = existing
    else:
        name = name_for_folder(folder)
        profile = {"name": name, "game_folder": os.path.abspath(folder).replace(os.sep, "/"), "engine": "web-live",
                   "source_language": origin, "target_language": dest_lang, "backend": backend,
                   "live": "service", "file": []}
        path = os.path.join(profiles_folder(), name + ".json")
    scan.save_json(path, profile)
    log("== 2/3 Encrypted texts: PatchSmith translates them while you play, in the game page (the encrypted file is "
        "not touched)")
    return path


def live_translation(folder):
    """(profile, active) if the folder's game has translation while playing (Unity, live web), otherwise (profile or
    None, None)."""
    path = find_profile(folder)
    if not path:
        return None, None
    try:
        profile = _read_profile(path)
    except (OSError, ValueError):
        return None, None
    if profile.get("engine") not in ("unity", "web-live"):
        return profile, None
    return profile, profile.get("live") != "none"


def set_live(folder, enable, log=print, ai=None):
    """Turns translation while playing on or off (the choice at the end of "Analyze and translate"): it stays in the
    game profile and is applied to the game right away if it is closed (if it is open, its translator stops and the
    rest applies from the next check at startup or from "Reapply"). Returns True if applied in the game. ai: whether
    the new sentences can go to the AI service, which costs money (None: as it was)."""
    from . import ai_service, xunity_service
    path = find_profile(folder)
    profile = _read_profile(path)
    profile["live"] = "service" if enable else "none"
    if ai is not None:
        profile["live_ai"] = ai_service.address() if ai and enable else False
    scan.save_json(path, profile)
    if not enable and xunity_service.stop(profile["name"]):
        log("Game translator stopped.")
    game = profile["game_folder"]
    if system.game_open(game):
        log("The game is open: the choice applies from the next time you start it.")
        return False
    if profile.get("engine") == "web-live":
        web_live_full(path, log=lambda m: log(DETAIL + m) if m.strip() else None, network=False,
                          backend=None)
    else:
        src_lang = profile.get("source_language")  # the one XUnity is already configured with, if "auto"
        if src_lang in (None, language.AUTO):
            src_lang = _xunity_source(game) or "en"
        adapter_unity.install(game, src_lang, profile["target_language"],
                               profile["name"], lambda m: log(DETAIL + m),
                               local=path if enable else "none")
    log("Translation while playing: on." if enable else
        "Translation while playing: disabled (only previously saved translations).")
    return True


def _xunity_source(folder):
    """The language XUnity translates from in this game, None if it is not in it."""
    ini = adapter_unity.read_ini(os.path.join(folder, *adapter_unity.CONFIG_XUNITY.split("/")))
    return (ini.get("General") or {}).get("FromLanguage") or None


def web_live_full(profile_path, log=print, network=True, backend="google", outcome=None):
    """Installs (or updates) the live translation of a web game with encrypted files: the script in preload.js and the
    translations already made (the game's translation memory). No pre-translation: the texts are known only while the
    game is played."""
    profile = _read_profile(profile_path)
    folder, a = profile["game_folder"], profile["target_language"]
    src_lang = profile.get("source_language")
    # (the texts are encrypted: the language cannot be detected first)
    src_lang = "en" if src_lang in (None, language.AUTO) else src_lang
    if system.game_open(folder):
        log("The game is open: close it and try again.")
        _mark(outcome, "GAME_OPEN", "The game is open.", engine="web", actions=["close_game"])
        return False
    if network and backend not in (None, "fake", "none") and profile.get("backend") != backend:
        profile["backend"] = backend  # used by the translator started by the game
        scan.save_json(profile_path, profile)
    project = Project(profile_path, log, test=backend == "fake")
    if network and backend:
        project.renew_ready_words(src_lang)
    outside = project.to_adapt() if network and backend else []
    active = profile.get("live") != "none"
    if outside or (network and backend == "local"):
        translator = _translator(backend, log)
        if outside:  # the user's glossary, or the main character, has changed since they were translated
            project.translate_texts(outside, translator, src_lang, a)
        if isinstance(translator, NotInstalled):  # (the sentences while playing need it: nothing goes into the game)
            translator.confirm(profile["name"], [])
    n = adapter_web_live.install(folder, profile_path, profile["name"], src_lang, a, project.for_game(), log,
                                  active=active)
    from . import xunity_service
    expected = xunity_service.expected_translators(profile) if active else []
    live = "ai" if "ai" in expected else "local" if "local" in expected else ("online" if expected else "none")
    log("  Phrases while playing: %s" % LIVE.get(live, live))
    _mark(outcome, "OK", REASON_WEB_LIVE, engine="web", written=True, translated_items=n, live=live,
           actions=["install_local"] if live == "none" else [])
    return True


def _translator(name, log):
    """The translator for the texts of a game. The local one, if it is still to be installed, does not stop the work
    here: it stops at the first text to translate, when it is known how many they are (backend.NotInstalled)."""
    try:
        return create_backend(name, log)
    except BackendError as e:
        if name != "local" or e.code != "TRANSLATOR_MISSING":
            raise
        return NotInstalled(e, log)


def analyze_and_translate(folder, origin="auto", dest_lang=None, backend="google", log=print,
                       force=False, regenerate=False, translate_anyway=False, consent=False, reuse=None, shared=None,
                       any_folder=False):
    """Complete procedure. Returns (profile_path, completed, outcome); the outcome for the interface (code, counts,
    reason, actions: see outcome.py) is in outcome["outcome"]. reuse: the game profile of the same game in another
    folder (see same_games) whose translations to reuse: if that folder is no longer there the game profile moves to
    this one, otherwise its translations are copied into the new game profile before translating. shared: a file with a
    translation of this game made by someone else (see shared_translation), used before translating the rest.
    any_folder: texts are looked for also in a folder without any program (from the command line)."""
    unity_texts.forget()  # (its files may have changed since the last operation)
    try:
        path, completed, outcome = _analyze_and_translate(folder, origin, dest_lang, backend, log, force, regenerate,
                                                          translate_anyway, consent, reuse, shared, any_folder)
        e = outcome.get("outcome")
        if path and e is not None and e.written:
            profile = _read_profile(path)
            a, folder = profile["target_language"], profile["game_folder"]
            e.extra["game_folder"] = folder
            if letter_by_letter(folder, a):
                log("  ! " + LETTER_BY_LETTER % language.label(a))
                e.extra["writing"] = LETTER_BY_LETTER % language.label(a)
        return path, completed, outcome
    finally:
        unity_texts.forget()


def _analyze_and_translate(folder, origin, dest_lang, backend, log, force, regenerate, translate_anyway, consent,
                           reuse, shared, any_folder):
    folder = _own_folder(folder, log)
    games = _several_games(folder)
    if games:
        reason = chosen_folder.SEVERAL % games
        log(reason)
        return None, False, _mark({}, "WRONG_FOLDER", reason)
    if not installed_translation(folder) and without_originals(folder):
        log(REASON_WITHOUT_ORIGINALS)
        return None, False, _mark({}, "NO_ORIGINALS", REASON_WITHOUT_ORIGINALS)
    moved = bool(reuse) and _move_profile(reuse, folder, log)
    path, outcome = prepare(folder, origin, dest_lang, backend, log, force, regenerate, translate_anyway,
                              consent, any_folder)
    interruption.check()  # stopped during the analysis: no questions or writes afterwards
    if not path:
        if "outcome" not in outcome:  # every exit has its own outcome: this is only a fallback
            _mark(outcome, "NOT_SUPPORTED", "I haven't found a safe way to translate this game.",
                   actions=["create_report"])
        if outcome.get("program"):  # (after the answer it starts again, with the same choices)
            outcome["outcome"].extra.update(reuse=False if moved else reuse, regenerate=regenerate)
        return None, False, outcome
    if reuse and not moved:
        _copy_translations(reuse, path, log)
    if shared:  # (without a translator ready: only its translations and the saved ones)
        backend = shared_translation.receive(path, shared, log, backend)
    profile = _read_profile(path)
    if profile.get("engine") == "godot":
        log("== 3/3 Translation of the game's texts (game files are not modified)")
        is_ready = godot_complete(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready and profile["godot"].get("texts"):
            log("Done. Start the game as usual: the texts appear in %s." % language.label(profile["target_language"]))
        elif is_ready:
            log("Done. Start the game with the %s language selected: the texts appear in %s." % (
                language.label(profile["godot"]["language"]), language.label(profile["target_language"])))
        elif adapter_godot.manifest_present(os.path.dirname(os.path.join(
                profile["game_folder"], *profile["godot"]["pck"].split("/")))):
            log("Partly done: some texts were left untranslated (see above).")
        return path, bool(is_ready), outcome
    if profile.get("engine") == "renpy":
        log("== 3/3 Translation of the game's scripts (game files are not modified)")
        is_ready = renpy_full(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready:
            log(outcome["outcome"].reason)
        elif adapter_renpy.manifest_present(profile["game_folder"]):
            log("Partly done: some texts were left untranslated (see above).")
        return path, bool(is_ready), outcome
    if profile.get("engine") == "gettext":
        log("== 3/3 Translation of the game's catalogues (automatic backup of those that are replaced)")
        is_ready = gettext_full(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready:
            log(outcome["outcome"].reason)
        elif adapter_gettext.manifest_present(profile["game_folder"]):
            log("Partly done: some texts were left untranslated (see above).")
        return path, bool(is_ready), outcome
    if profile.get("engine") == "web-live" and trial.running():
        _mark(outcome, "NOTHING_TO_DO", "The texts of this game are encrypted: PatchSmith sees them only while you "
                                        "play, so there are no phrases to try before.", engine="web")
        return path, False, outcome
    if profile.get("engine") == "web-live":
        log("== 3/3 Live translation (automatic backup of preload.js)")
        is_ready = web_live_full(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready:
            log("Done. Start the game: the phrases get translated while you play (the first time they appear in "
                "English for a moment).")
        return path, bool(is_ready), outcome
    if profile.get("engine") == "unity":
        log("== 3/3 Installation of BepInEx + XUnity.AutoTranslator (no game files are modified)")
        is_ready = unity_full(path, log, network=True, anticheat=has_anticheat(outcome), backend=backend,
                                outcome=outcome)
        if is_ready is False and adapter_unity.manifest_present(profile["game_folder"]):
            log("Partially complete: XUnity is installed, but the pre-translation is not yet complete (see above).")
        if is_ready:
            no_live = getattr(outcome.get("outcome"), "live", None) == "none"
            log("Done. Start the game: the pre-translated phrases appear already translated; the others (e.g., "
                "texts")
            log("generated on the fly) %s. In the game: ALT+T toggles original/translated."
                % ("for now they stay untranslated (see above)" if no_live else "they are being translated live"))
        return path, bool(is_ready), outcome
    if profile.get("engine") == "unreal":
        log("== 3/3 Translating the .locres files and writing the patch pak (the original paks are not touched)")
        is_ready = unreal_full(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready:
            original = outcome["outcome"].extra.get("original_language")
            log("Done. The language to select in the game is %s: the translation" % original if original else
                "Done. The original language must be selected in the game (usually English): the translation")
            log("takes its place. To go back to the original: 'Restore originals'.")
        elif adapter_unreal.manifest_present(profile["game_folder"]):
            log("Partly done: some texts were left untranslated (see above).")
            _after_attempts(outcome, log)
        return path, bool(is_ready), outcome
    if profile.get("engine") == "xna":
        log("== 3/3 Translation of .NET resources and satellite creation (game files are not modified)")
        is_ready = xna_full(path, log, network=True, backend=backend, outcome=outcome)
        if is_ready:
            log("Done. In the game, keep (or select) the original language, usually English: the translation")
            log("takes its place. To go back to the original: 'Restore originals'.")
        elif adapter_xna.manifest_present(profile["game_folder"]):
            log("Partly done: some texts were left untranslated (see above).")
            _after_attempts(outcome, log)
        return path, bool(is_ready), outcome
    log("== 3/3 Translation and writing into the game (automatic backup of the originals)")
    if backend == "fake":
        log("  (offline test: fake translations go into a separate memory)")
    p = Project(path, log, test=(backend == "fake"))
    completed = p.translate(_translator(backend, log))
    if trial.running():  # (with texts to translate the trial has already ended: what follows is for a translated game)
        _apply_outcome(outcome, p, profile.get("engine") or ("web" if game_supported(outcome)[1] else None))
        return path, completed, outcome
    if _left_in(p) and completed:
        log("Partly done. " + _left_in(p))
    else:
        log("Done. Start the game to see the translation." if completed else
            "Partly done: some texts were left untranslated (see above).")
    _log_typed(p, log)
    if profile.get("engine") == "gamemaker":
        _after_writing(p.profile, log, outcome, set_=backend != "fake")
    elif profile.get("engine") != "unity-localization":
        for code in sorted({f["language"] for f in p.profile["file"] if f.get("language")}):
            log("In the game, keep the %s language selected: its texts are now translated."
                % language.known_label(code))
    else:
        source = profile.get("source_language") if profile.get("source_language") not in (None, language.AUTO) else "en"
        log("In the game, keep the %s language selected: its texts are now translated."
            % (language.endonym(source) or language.label(source)))
    _apply_outcome(outcome, p, profile.get("engine") or ("web" if game_supported(outcome)[1] else None))
    if not completed:
        _after_attempts(outcome, log)
    return path, completed, outcome


def try_phrases(folder, origin="auto", dest_lang=None, backend="google", log=print, force=False,
                translate_anyway=False, any_folder=False):
    """Translates only a few phrases of the game, to see how the translator does (see trial.py): nothing is written into
    the game, and its profile and its saved translations stay as they were. Returns trial.Finished.result, or the
    Outcome that says why there is nothing to try."""
    from . import ai_service

    def _log(message):
        if not (trial.folder() and trial.folder() in message):  # (the files of the copy)
            log("== 3/3 Trial of a few phrases" if message.startswith("== 3/3") else message)

    agreed = dict(ai_service._AGREED)
    try:
        with trial.run(profiles_folder(), data_folder("memory")):
            outcome = analyze_and_translate(folder, origin, dest_lang, backend, _log, force=force,
                                            translate_anyway=translate_anyway, any_folder=any_folder)[2]
        return outcome.get("outcome") or Outcome("NOTHING_TO_DO", "I haven't found any phrases to translate.")
    except trial.Finished as finished:
        if not finished.result["pairs"]:
            return Outcome("NOTHING_TO_DO", "I haven't found any phrases to translate.")
        for original, translation in finished.result["pairs"]:
            log(DETAIL + "  %r -> %r" % (original, translation))
        return finished.result
    finally:  # (the yes to the cost of 20 phrases is not a yes for the whole game, even a small one)
        ai_service._AGREED.clear()
        ai_service._AGREED.update(agreed)


def _reason_already_in(src_lang, dest_lang):
    return "The game is already in %s: there's nothing to translate." % language.already_label(src_lang, dest_lang)


def _reason_official(dest_lang, codes=()):
    """codes: the languages the game has; if it has only the other variety of Portuguese or Spanish, the sentence says
    which one."""
    return official_language.official_reason(dest_lang, language.best(codes, dest_lang))


def _reason_no_text(outcome, folder):
    """Why there is nothing to translate, worded for the type of game (what the detection saw)."""
    if outcome.get("no_text_reason"):  # (Godot: what its package contains)
        return outcome["no_text_reason"]
    engine = outcome.get("main_engine")
    if _out_of_reach(outcome):
        return _out_of_reach(outcome)[1]
    if engine == "GameMaker":
        return ("The text in this GameMaker game is located within the game's data file (data.win), not in separate "
                "text files: PatchSmith doesn't know how to translate them yet.")
    if engine in ("XNA", "FNA", "MonoGame"):
        return ("I haven't found this game's texts in the files that PatchSmith can read: they may be in its code, "
                "which PatchSmith doesn't yet know how to translate.")
    if engine:
        return ("I haven't found any files with text that PatchSmith can read (game engine: %s)." % engine)
    return "I couldn't recognize the game's engine and found no files with texts to translate."


def _reason_discarded(n):
    """Whole sentences, singular and plural (pieces cannot be translated in the interface's language)."""
    if n == 1:
        return ("One translation was not written because the game wouldn't display it properly (a shape "
                "different from the original, or characters its fonts don't have).")
    if n:
        return ("%d translations were not written because the game wouldn't display them properly (a shape "
                "different from the original, or characters its fonts don't have)." % n)
    return ""


def _write_outcome(outcome, project, texts, written, engine, live=None, reason="", actions=(), refused=()):
    """Outcome of the engines that write the translations from the translation memory into the game (Unity, Unreal,
    XNA): OK, PARTIAL or TRANSLATOR_BLOCKED, with the translated texts and those left untranslated. actions: extra
    ones (e.g. for Unity's new sentences without a translator). refused: the texts with a translation that the game
    would not show well."""
    if outcome is None:
        return
    unique = list(dict.fromkeys(t for t in texts if isinstance(t, str)))
    missing = [t for t in unique if not (isinstance(project.memory.get(t), str) and project.memory.get(t))]
    refused = [t for t in unique if t in refused and project.memory.get(t)]
    remaining = missing + refused
    fields = dict(engine=engine, written=written, translated_items=len(unique) - len(remaining),
                 remaining=len(remaining), remaining_examples=remaining[:20], live=live, extra=_extra_attempts(project))
    if refused:  # (for "Fix translations": the "Not written to the game" list, see outcome.py)
        fields["extra"]["discarded"] = len(refused)
    if project.translation_outcome == "TRANSLATOR_BLOCKED" and missing:
        _mark(outcome, "TRANSLATOR_BLOCKED", project.translation_reason, actions=["use_local"] + list(actions),
               **fields)
    elif remaining or not written:
        reasons = [reason or ("" if written else "I haven't written anything in the game."),
                   _reason_discarded(len(refused))]
        # texts never translated (not just refused): another translator may help
        _mark(outcome, "PARTIAL", "\n".join(filter(None, reasons)),
               actions=(["use_local"] if missing or not refused else []) + list(actions), **fields)
    else:
        _mark(outcome, "OK", reason, actions=list(actions), **fields)


def _apply_outcome(outcome, project, engine):
    """Outcome after Project.translate or apply (games with text files: web, GameMaker, Unity Localization...)."""
    if outcome is None:
        return
    r = project.last_apply or {"ok": 0, "missing": 0, "examples": [], "discarded": 0, "writes": 0,
                                    "is_open": False, "blocked": []}
    # written: the game has at least one translation (a file rewritten without translations does not count)
    fields = dict(engine=engine, written=r["writes"] > 0 and r["ok"] > 0, translated_items=r["ok"],
                 remaining=r["missing"], remaining_examples=r["examples"], extra=_extra_attempts(project))
    if outcome.get("added_language"):
        fields["extra"]["added_language"] = outcome["added_language"]
    entries = project.profile.get("file") or []
    if entries and all(v.get("format") == "gamemaker-code" for v in entries):
        fields["extra"]["in_code"] = True  # no language to choose in the game
    if engine == "unity-localization":
        fields["extra"].update(_writing_extra(project.profile))
    left_in = project.profile.get("texts_left_in")  # (see _out_of_reach) never the outcome of a translated game
    if left_in:
        fields["extra"]["left_in"] = left_in
    left_in = _left_in(project)
    if r["is_open"]:
        _mark(outcome, "GAME_OPEN", "The game is open: the translations are ready and saved, but I haven't written "
                                       "them to the game.", actions=["close_game", "reapply"], **fields)
    elif r["blocked"]:
        reason, fields["extra"]["blocked"] = _reason_blocked(r["blocked"])
        _mark(outcome, "PARTIAL" if fields["written"] else "PERMISSIONS", reason, actions=["reapply"], **fields)
    elif project.translation_outcome == "NOTHING_TO_DO":
        fields.update(remaining=0, remaining_examples=[])  # (they are in the player's language)
        _mark(outcome, "NOTHING_TO_DO", project.translation_reason, **fields)
    elif project.translation_outcome == "TRANSLATOR_BLOCKED" and r["missing"]:
        _mark(outcome, "TRANSLATOR_BLOCKED", project.translation_reason, actions=["use_local"], **fields)
    elif r["missing"]:
        # whole sentences, singular and plural (pieces cannot be translated in the interface's language)
        reason = _reason_discarded(r["discarded"]) or left_in or ""
        if r["discarded"]:  # (for "Fix translations": the "Not written to the game" list, see outcome.py)
            fields["extra"]["discarded"] = r["discarded"]
        # texts never translated (not just rejected): another translator may help
        _mark(outcome, "PARTIAL", reason, actions=["use_local"] if r["missing"] > r["discarded"] else [], **fields)
    elif left_in:
        _mark(outcome, "PARTIAL", left_in, **fields)
    else:
        _mark(outcome, "OK", **fields)


def _reason_blocked(blocked):
    """(reason, 'disk' if it is full or 'files') for the game's files that could not be written:
    Project.last_apply["blocked"]. The next step is said by outcome.window."""
    error = blocked[0][1]
    if any(e.errno == errno.ENOSPC for _, e in blocked):
        return "The translations are saved, but not all of them are in the game: the disk is full.", "disk"
    names = ", ".join(os.path.basename(p) for p, _ in blocked[:3]) + (", ..." if len(blocked) > 3 else "")
    return ("The translations are saved, but I couldn't write them into these files of the game: %s (%s)." % (
        names, (error.strerror or type(error).__name__).rstrip("."))), "files"


def _writing_extra(profile):
    """For the outcome of a Unity game: {"writing": how the texts look} if the language needs PatchSmith's plugin
    (adapter_unity.needs_writing) and it is not in the game."""
    a = profile["target_language"]
    if not adapter_unity.needs_writing(a) or os.path.exists(os.path.join(
            profile["game_folder"], *adapter_unity.WRITING_PLUGIN.split("/"))):
        return {}
    return {"writing": adapter_unity.writing_note(a)}


def letter_by_letter(folder, dest_lang):
    """True if the game's engine draws the messages one letter at a time, from left to right, and the language can't be
    read like that (adapter_unity.WRITING_LANGS): Godot 3 and RPG Maker, except MZ."""
    if not adapter_unity.needs_writing(dest_lang):
        return False
    try:
        pck = adapter_godot.find_pck(folder)
        if pck is not None:
            return pck.major == godot3.MAJOR
        versions = [v for _, v in adapter_rpgmaker.roots(folder) + adapter_rgss.roots(folder)[0]]
    except (OSError, adapter_godot.GodotError):
        return False
    return bool(versions) and "MZ" not in versions


def _after_writing(profile, log, outcome, set_=True):
    """GameMaker, after writing the translations: if the translation is an added language, sets it in the options
    saved by the game (or says how to choose it); otherwise says to leave the original language."""
    folder = profile["game_folder"]
    entries = [v for v in profile.get("file", []) if v.get("new_language")]
    written_texts = [v for v in entries if os.path.exists(os.path.join(folder, *v["new_language"].split("/")))]
    if entries and not written_texts:
        log("The translation is NOT in the game (see above: if the game was open, close it and press 'Analyze and "
            "translate' again, which uses the translations already saved).")
        return
    if all(v.get("format") == "gamemaker-code" for v in profile.get("file", [])):
        return  # (texts written in the game's code: there is no language to choose)
    if not entries:
        log("In the game, keep the %s language selected: its texts are now translated."
            % language.label(profile.get("file_language") or "en"))
        return
    name = os.path.splitext(os.path.basename(written_texts[0]["new_language"]))[0]
    is_set = False
    if set_:
        is_set, lines = official_language.set_added_language(
            folder, name, folder_languages(folder, written_texts[0]["path"]), log,
            source=os.path.splitext(os.path.basename(written_texts[0]["path"]))[0])
        for r in lines:
            log("  " + r)
    outcome["added_language"] = {"name": name, "is_set": is_set}
    log("In the game, the translation is the language '%s': %s. The original remains selectable in the menu." % (
        name, "I've already set it up in the game's options" if is_set else
        "choose it in Options > Language (using the arrows)"))


def installed_translation(folder):
    """True if the folder has a PatchSmith machine translation (modified files or added components)."""
    try:
        root = adapter_unity.find_root(folder)
        if adapter_renpy.manifest_present(folder) or adapter_gettext.manifest_present(folder):
            return True
        translated_items = [p for p in find_info(folder) if not configurator.configurator_file(p)]
        return bool(translated_items or adapter_unity.manifest_present(folder) or
                    (root and adapter_unity.manifest_present(root)) or adapter_unreal.manifest_present(folder)
                    or adapter_xna.installed(folder) or adapter_godot.manifest_present(folder))
    except (OSError, ValueError):
        return False


def without_originals(folder):
    """True if the files of the game in this folder are PatchSmith's translation and their originals are missing: a game
    moved or reinstalled without the copies that PatchSmith keeps next to its files."""
    own = find_profile(folder)
    for test in (False, True):  # (the test translator has saved translations of its own)
        for path in [own] if own else [g["profile"] for g in same_games(folder, test=test)]:
            try:
                project = Project(path, log=lambda _: None, test=test)
            except (OSError, ValueError, RuntimeError):
                continue
            if not project.memory:
                continue
            project.profile["game_folder"] = os.path.abspath(folder).replace(os.sep, "/")
            files = [(project._game_path(f["path"]), f) for f in project.profile.get("file") or []
                     if f.get("path") and f.get("format") != "web-ui" and not archive.split(f["path"])]
            files = sorted(((os.path.getsize(p), p, f) for p, f in files if os.path.isfile(p)
                            and not os.path.exists(p + BACKUP_SUFFIX)), key=lambda x: x[:2])
            # a few of them are enough, not the smallest ones: a file with two texts does not tell. Most of them: in the
            # game's own edition in that language the names of some things can be the same as in our translation
            looks = [project._looks_translated(p, f) for _, p, f in files[len(files) // 2:][:5]]
            if 2 * looks.count(True) > len(looks) - looks.count(None):
                return True
    return False


def _removed_by_the_player(*folders):
    """The games in these folders are no longer translated because the player wanted so: "Installed games…" must not say
    that they lost the translation (see checks.translation_state)."""
    from . import checks
    for path, profile in list(list_profiles()):
        if profile.get("game_folder") and any(_inside(profile["game_folder"], d) for d in folders if d):
            try:
                checks.forget_seen(path)
            except OSError:
                pass


def restore(folder, log=print, outcome=None):
    """Puts back the originals of all the modified files, even without a game profile; the game's language last.
    With the game open it touches nothing (files in use cannot be put back and the game would rewrite its
    settings). Returns True if everything is fine; the outcome (see outcome.py) goes into outcome["outcome"]."""
    folder = _own_folder(folder, log)
    path = find_profile(folder)
    root = registered = folder
    if path:
        with open(path, encoding="utf-8") as f:
            root = registered = legacy.load(f)["game_folder"]
        # also look in the chosen folder, if it contains the registered one
        if _inside(root, folder):
            root = folder
    for d in dict.fromkeys(os.path.abspath(x) for x in (folder, registered, root) if x and os.path.isdir(x)):
        try:
            is_open = system.game_open(d)
        except system.SysError as e:
            log(str(e))
            _mark(outcome, "GAME_OPEN", str(e), actions=["close_game"])
            return False
        if is_open:
            log("The game is open: close it and run 'Restore originals' again. I haven't touched anything.")
            _mark(outcome, "GAME_OPEN", "The game is open.", actions=["close_game"])
            return False
    remove_unfinished(root)
    modified = find_info(root)
    candidates = [registered, root, folder, adapter_unity.find_root(folder)]
    if not path:  # parent folder with several registered games: I consider all of them
        candidates += [p.get("game_folder") for _, p in list_profiles()
                      if p.get("game_folder") and _inside(p["game_folder"], folder)]
    unity = list(dict.fromkeys(os.path.abspath(d) for d in candidates
                               if d and adapter_unity.manifest_present(d)))
    unreal = list(dict.fromkeys(os.path.abspath(d) for d in candidates
                                if d and adapter_unreal.manifest_present(d)))
    xna = list(dict.fromkeys(os.path.abspath(d) for d in candidates
                             if d and os.path.isdir(d) and adapter_xna.installed(d)))
    godot = list(dict.fromkeys(os.path.abspath(d) for d in candidates
                               if d and adapter_godot.manifest_present(d)))
    renpy = list(dict.fromkeys(os.path.abspath(d) for d in candidates + adapter_renpy.find_games(folder)
                               if d and adapter_renpy.manifest_present(d)))
    catalogues = list(dict.fromkeys(os.path.abspath(d) for d in candidates
                                    if d and adapter_gettext.manifest_present(d)))
    languages = list(dict.fromkeys(os.path.abspath(d) for d in candidates if d and official_language.is_set(d)))
    added = (unity, unreal, xna, godot, renpy, catalogues, languages)
    if modified and not any(added) and not any(os.path.exists(p) for p in modified) and \
            not detection.detect(root).get("main_engine"):  # (otherwise an update has removed or renamed those files)
        log(REASON_MOVED_AWAY)  # (the originals kept here are the only ones left)
        _mark(outcome, "NO_ORIGINALS", REASON_MOVED_AWAY)
        return False
    if not modified and not any(added) and without_originals(folder):
        log(REASON_WITHOUT_ORIGINALS)
        _mark(outcome, "NO_ORIGINALS", REASON_WITHOUT_ORIGINALS)
        return False
    if not modified and not any(added):
        log("No files modified in this folder: the game is already in its original state.")
        _removed_by_the_player(folder, registered)
        _mark(outcome, "ALREADY_ORIGINAL", "I haven't found any PatchSmith changes in this folder: the game is "
                                        "already in its original state.")
        return False
    name = os.path.splitext(os.path.basename(path))[0] if path else name_for_folder(root)
    for d in unity:
        adapter_unity.uninstall(d, name, log)
    for d in unreal:
        adapter_unreal.uninstall(d, log)
    for d in xna:
        adapter_xna.uninstall(d, log)
    for d in godot:
        adapter_godot.uninstall(d, log)
    for d in renpy:
        adapter_renpy.uninstall(d, log)
    for d in catalogues:
        adapter_gettext.uninstall(d, log)
    for p in modified:  # added languages (e.g. local/italian.json): the game's options must not keep them
        info = read_info(p) or {}
        additions = [os.path.splitext(n)[0] for n in info.get("created", []) if n.lower().endswith(".json")]
        if additions and gamemaker.roots(root):
            source = os.path.splitext(os.path.basename(p))[0]
            names = {os.path.splitext(n)[0] for n in os.listdir(os.path.dirname(p)) if n.lower().endswith(".json")}
            if official_language.put_back_added_language(root, additions, source, names, log) is False:
                log("I haven't removed the translation: the game would restart with a language that no longer exists. "
                    "Close the game, check that its options are not read-only, and repeat 'Restore originals'.")
                _mark(outcome, "PERMISSIONS", "I haven't removed the translation: I can't change the chosen language "
                                           "in the game's options, which would revert to a language that no longer "
                                           "exists. Please check that the game's options are not read-only.",
                      actions=["close_game"])
                return False
    blocked_files = []
    for p in modified:
        try:
            restore_file(p, log)
        except (OSError, RuntimeError) as e:
            blocked_files.append(os.path.basename(p))
            log("  ! %s not restored (%s)" % (os.path.basename(p), e))
    language_unrestored = False
    for d in languages:  # last: a problem here must not prevent removing the translation
        try:
            if official_language.restore(d, log) is False:
                language_unrestored = True
        except Exception as e:
            language_unrestored = True
            log("  ! I wasn't able to set the game language back to its original setting (%s: %s): please select it "
                "from the game menu."
                % (type(e).__name__, e))
    if blocked_files:
        log("Still to put back: %s. Close the programs that use them (antivirus included) and repeat 'Restore "
            "originals'." % ", ".join(blocked_files))
        _mark(outcome, "PERMISSIONS", "Still to put back: %s." % ", ".join(blocked_files[:5]),
               actions=["close_game", "create_report"])
        return False
    if language_unrestored:
        log("Originals restored, except the game language (see above): repeat 'Restore originals' to try again.")
        _mark(outcome, "PARTIAL", "Originals restored, except the game language: choose it in the game menu, or press "
                                   '"Restore originals" again to try again.')
        return False
    log("Originals restored.")
    _removed_by_the_player(folder, registered)
    _mark(outcome, "OK", "Originals restored.")
    return True


def reapply(folder, log=print, test=False, outcome=None):
    """Rewrites the saved translations into the game, without network. True if everything is translated; the outcome
    (see outcome.py) goes into outcome["outcome"] (and GameMaker's added language into outcome["added_language"])."""
    folder = _own_folder(folder)
    path = find_profile(folder)
    if not path:
        log("No existing translation for this folder.")
        _mark(outcome, "NOTHING_TO_DO", "There is no saved translation for this folder: use 'Analyze and translate' "
                                        "first.")
        return False
    profile = _read_profile(path)
    if profile.get("engine") not in ("unity", "unreal", "xna"):  # (their installation looks by itself)
        # the game can have received an anti-cheat system with an update, after it was translated; the check after
        # playing presses "Reapply" on its own
        found = detection.detect(profile["game_folder"])
        if has_anticheat(found):
            _refuse_anticheat(profile["game_folder"], found, log)
            if outcome is not None:
                outcome["outcome"] = found["outcome"]
            return False
    if profile.get("engine") == "godot":  # override.cfg, script and saved translations, without network
        return bool(godot_complete(path, log, network=False, backend="fake" if test else None, outcome=outcome))
    if profile.get("engine") == "renpy":  # the scripts with the saved translations, without network
        return bool(renpy_full(path, log, network=False, backend="fake" if test else None, outcome=outcome))
    if profile.get("engine") == "gettext":  # the catalogues with the saved translations, without network
        return bool(gettext_full(path, log, network=False, backend="fake" if test else None, outcome=outcome))
    if profile.get("engine") == "web-live":  # the script in preload.js and the saved translations, without network
        return bool(web_live_full(path, log, network=False, backend="fake" if test else None, outcome=outcome))
    if profile.get("engine") == "unity":  # reinstalls from the components already downloaded, with saved translations
        try:
            return bool(unity_full(path, log, network=False, backend="fake" if test else "google", outcome=outcome))
        finally:
            unity_texts.forget()
    if profile.get("engine") == "unreal":
        return bool(unreal_full(path, log, network=False, backend="fake" if test else "google", outcome=outcome))
    if profile.get("engine") == "xna":
        return bool(xna_full(path, log, network=False, backend="fake" if test else "google", outcome=outcome))
    project = Project(path, log, test=test)
    done = project.apply()
    _log_typed(project, log)
    if profile.get("engine") == "gamemaker":
        _after_writing(project.profile, log, outcome if outcome is not None else {}, set_=not test)
    _apply_outcome(outcome, project, profile.get("engine") or ("web" if any(
        v.get("format") == "web-ui" for v in profile.get("file", [])) else None))
    return done


def retranslate(folder, texts=None, backend="local", log=print, test=False, outcome=None, model=None,
                for_glossary=False, for_fast=False, fixes=False):
    """"Fix translations": re-translates the chosen texts now (texts=None: all the machine translations and the texts
    left untranslated; fixes made by hand stay), see corrections.retranslate, and then rewrites them into the game like
    "Reapply" (with the game closed: with the game open the new translations stay saved and the outcome says to press
    "Reapply"). model: the local translator model to use (e.g. '12b'). for_glossary: only the machine translations that
    do not respect the user's glossary or the main character (Project.to_adapt), among 'texts' if given. for_fast: only
    those of the Fast model. fixes: the user has just fixed some translations, which are written into the game also if
    the re-translation stops.
    True if everything is fine; the outcome in outcome["outcome"], with extra["retranslation"] = {retranslated,
    remaining_count, texts, interrupted}."""
    from . import corrections
    path = find_profile(folder)
    if not path:
        log("No existing translation for this folder.")
        _mark(outcome, "NOTHING_TO_DO", "There is no saved translation for this folder: use 'Analyze and translate' "
                                        "first.")
        return False
    try:
        translator = corrections.create_translator("fake" if test else backend, model, log)
        result = corrections.retranslate(path, texts, translator, log, test=test, for_glossary=for_glossary,
                                         for_fast=for_fast)
        interruption.check()
    except BaseException:
        if fixes:
            stopped = interruption.request()
            interruption.reset()
            try:
                reapply(folder, log, test=test, outcome={})
            finally:
                if stopped:
                    interruption.request_stop()
        raise
    registered = _read_profile(path).get("game_folder") or folder
    try:
        is_open = os.path.isdir(registered) and system.game_open(registered)
    except system.SysError:
        is_open = True
    if is_open:
        log("The game is open: the new translations are saved; I'll write them into the game with 'Reapply' when it's "
            "closed.")
        _mark(outcome, "GAME_OPEN", "The new translations are saved, but the game is open: I haven't written them "
                                       "to the game yet.", actions=["close_game", "reapply"])
        done = False
    else:
        done = reapply(folder, log, test=test, outcome=outcome)
    if outcome is not None and outcome.get("outcome") is not None:
        outcome["outcome"].extra["retranslation"] = result
    return done and not result["interrupted"]


FEW_FAST = 10  # fewer than these translations of the Fast model are not worth a question


def offer_quality(path, outcome, log=None, model=None):
    """After "Analyze and translate" with the Quality model: if the game still has translations of the Fast one, which
    stay as they are because they are already done, the outcome says how many and offers to redo them. model: the
    Quality model that will redo them (the one chosen in the menu)."""
    if not path or not outcome.written or outcome.code not in ("OK", "PARTIAL"):
        return
    texts = Project(path, lambda _m: None).fast_texts()
    if len(texts) >= FEW_FAST:
        from . import ollama
        from .backend import Local
        quality = Local(model or ollama.quality_model(), log=log)
        outcome.extra["fast"] = {"texts": len(texts), "seconds": quality.estimate([len(t) for t in texts])}
        outcome.actions.append("quality")


class RestartError(RuntimeError):
    """"Start over" did not start (code: a code from outcome.CODES, for the window)."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def start_over(folder, log=print, test=False, backend=None):
    """"Start over" (Fix translations): puts back the game's original files (like "Restore originals": the text scan
    must see the originals, not the translated files) and sets aside all the saved translations, the ones fixed by
    hand too, in memory/copies/<game>-<date>/ (nothing is lost), so that the next "Analyze and translate" (with
    regenerate) translates everything again. The saved translations are the game's translation memory with the machine
    translations, the texts with problems and the fixes to write; for Unity also the XUnity cache saved by "Restore".
    From the shared translation memory, the short texts machine-translated for this game are removed (and kept in the
    copy): otherwise they would come back the same. If the originals cannot be put back (game open, locked files) it
    touches no translation (RestartError). backend: the translator that will translate again: if it is not there
    (not installed, missing key) or is paused, BackendError before touching anything (otherwise the game would be left
    without a translation). Returns the folder of the copy (None if there was nothing to set aside)."""
    from . import corrections
    from .project import problems_path
    path = find_profile(folder)
    if not path:
        return None
    if backend:
        translator = create_backend(backend, log)
        pause = translator.pause() if hasattr(translator, "pause") else None
        if pause:
            raise BackendError("%s To start completely fresh, you'll need a translator ready to go: I haven't touched "
                               "anything." % pause,
                                "TRANSLATOR_BLOCKED")
    profile = _read_profile(path)
    game, a, name = profile.get("game_folder") or folder, profile["target_language"], profile["name"]
    if backend and hasattr(translator, "confirm"):  # it costs the user money: a "No" must leave the translations here
        translator.confirm(name, list(Project(path, log, test=test).memory))
    put_back = {}
    log("Start over from scratch: first, I'm going to restore the original game files")
    restore(folder, log, outcome=put_back)
    e = put_back.get("outcome")
    if e is not None and e.code not in ("OK", "ALREADY_ORIGINAL", "PARTIAL"):
        raise RestartError("%s To start completely from scratch, you'll need the original files: I haven't saved any "
                           "translations." % (e.reason or "I wasn't able to put the original game files back."),
                               e.code if e.code in ("GAME_OPEN", "PERMISSIONS") else None)
    memory = memory_path(profile, test)
    file = [memory, problems_path(profile, test), corrections.previous_path(profile, test)]
    file += shared_translation.paths(profile, test)
    if not test:
        file += [memory[:-len(".json")] + tail for tail in (".automatiche.json", FAST_SUFFIX, same_names.TAIL)]
        file.append(corrections.to_write_path(profile))
        if profile.get("engine") == "unity":
            file += [adapter_unity._cache_path(game, a), adapter_unity._memory_folder(name)]
    present = [f for f in file if os.path.exists(f)]
    if not present:
        return None
    base = data_folder("memory", "copies", "%s-%s" % (name, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    copy_dir, n = base, 2
    while os.path.exists(copy_dir):  # (twice in the same second: never mix two copies)
        copy_dir, n = "%s-%d" % (base, n), n + 1
    os.makedirs(copy_dir)
    for f in present:
        dest = os.path.join(copy_dir, os.path.basename(f) if not os.path.normcase(f).startswith(
            os.path.normcase(os.path.abspath(game))) else "cache-nel-gioco-" + os.path.basename(f))
        shutil.move(f, dest)
    log("Previous translations set aside in %s (%d files): starting from scratch." % (copy_dir, len(present)))
    if not test:
        _remove_from_shared(profile, memory, copy_dir, log)
    return copy_dir


def _remove_from_shared(profile, memory, copy_dir, log):
    """Start over: the entries of the shared translation memory machine-translated for this game (provenance) are
    removed, and kept in the copy; those fixed by hand stay (they apply to all games)."""
    from .project import shared_path, shared_origin_path
    name, dest = profile["name"], profile["target_language"]
    end = "-%s.origine.json" % dest
    for file_name in os.listdir(os.path.dirname(memory)):
        if not (file_name.startswith("comune.") and file_name.endswith(end)):
            continue
        orig = file_name[len("comune."):-len(end)]
        try:
            origin = legacy.upgrade_entries(shared_file.read_json(shared_origin_path(orig, dest)))
            shared = shared_file.read_json(shared_path(orig, dest))
        except (OSError, ValueError):
            continue
        if not isinstance(origin, dict) or not isinstance(shared, dict):
            continue
        removed = [t for t, o in origin.items()
                   if isinstance(o, dict) and o.get("game") == name and not o.get("by_hand")]
        if not removed:
            continue
        with open(os.path.join(copy_dir, "comune.%s-%s.tolte.json" % (orig, dest)), "w", encoding="utf-8") as f:
            json.dump({t: shared.get(t) for t in removed}, f, ensure_ascii=False, indent=2)
        shared_file.save_merging(shared_path(orig, dest), {k: v for k, v in shared.items() if k not in removed},
                                    shared)
        shared_file.save_merging(shared_origin_path(orig, dest),
                                    {k: v for k, v in origin.items() if k not in removed}, origin)
        log("  Shared memory: Removed %d automatic translations from this game (saved in the copy)" % len(removed))


def note_font(profile_path, profile):
    """When XUnity gets a font for the letters that the game's fonts lack (adapter_unity.fallback_font), those seen
    missing until then can be used again: noted once in the game profile, together with the font."""
    ini = adapter_unity.read_ini(os.path.join(profile["game_folder"], *adapter_unity.CONFIG_XUNITY.split("/")))
    font = (ini.get("Behaviour") or {}).get(adapter_unity.FONT_KEY) or ""
    if font != (profile.get("fallback_font") or ""):
        profile["fallback_font"] = font
        if font:
            profile.pop("missing_chars", None)
        scan.save_json(profile_path, profile)


def unity_full(profile_path, log=print, network=True, anticheat=False, backend="google", outcome=None):
    """Installs/updates XUnity and pre-translates the game's texts into its cache.

    network=True: extracts the texts from the game's files and translates those not yet in memory with the chosen
    translator (which also becomes the game profile's one, read by the translator started by the game).
    network=False: puts back into the cache only the translations already in memory (no connection).
    PatchSmith translates the new sentences while the game is played (see profile["live"] and xunity_service).
    The outcome (see outcome.py) goes into outcome["outcome"]: live says who translates the new sentences (see
    _live).
    """
    profile = _read_profile(profile_path)
    folder, a = profile["game_folder"], profile["target_language"]
    backend = "google" if backend in (None, "xunity-google") else backend
    test = backend == "fake"
    from . import corrections
    translator = _translator(backend, log) if network else None  # before installing: missing key = no changes
    if isinstance(translator, NotInstalled) or trial.running():  # nothing goes into the game until there is one
        origin = adapter_unity.check(folder, adapter_unity.analyze(folder), profile["source_language"], a, log,
                                     anticheat)
        if not origin:
            _mark(outcome, "NOTHING_TO_DO", _reason_already_in(profile["source_language"], a), engine="unity")
            return False
        texts = adapter_unity.extract_texts(folder, adapter_unity.analyze(folder), origin, log)
        Project(profile_path, log, test=test).translate_texts(texts, translator, origin, a)  # (a trial ends here)
        if trial.running():
            _mark(outcome, "NOTHING_TO_DO", _reason_already_in(profile["source_language"], a), engine="unity")
            return False
        translator.confirm(profile["name"], [])  # (all already translated: the sentences while playing need it)
    interruption.check()
    # the translator started by the game reads the profile
    if network and not test and backend not in ("none", profile.get("backend")):
        profile["backend"] = backend
        scan.save_json(profile_path, profile)
    # new sentences while playing: always to PatchSmith's translator (if the plugin compiles), even with network=False
    # ("Reapply" after "Restore originals"); in the test it is left as it is (the test translation memory is another)
    choice = profile.get("live") if profile.get("live") in LIVE_CHOICES else "service"
    local = None if test else (profile_path if choice == "service" else
                                 "none" if choice == "none" else False)
    source = profile["source_language"]
    if not network and source == language.AUTO:  # already recognized: the game's files are not read again
        source = _xunity_source(folder) or source
    src_lang = adapter_unity.install(folder, source, a, profile["name"], log, anticheat=anticheat, local=local)
    if not src_lang:
        _mark(outcome, "NOTHING_TO_DO", _reason_already_in(profile["source_language"], a), engine="unity")
        return False
    if not test:
        note_font(profile_path, profile)
    project = Project(profile_path, log, test=test)
    failed = 0
    texts = []
    # wrong XUnity cache lines written by PatchSmith (or by its live translator): they are redone
    cache = {} if test else _cache_lines_to_redo(folder, a, src_lang, project, log)
    before = dict(project.memory)
    if network:
        info = adapter_unity.analyze(folder)
        texts = adapter_unity.extract_texts(folder, info, src_lang, log)
        log("  Pre-translation: %d game texts found" % len(texts))
        present = set(texts)
        texts += [t for t in cache if t not in present]
        present.update(cache)
        # the sentences translated while playing, when the user's glossary says otherwise now
        texts += [t for t in dict.fromkeys([*project.renew_ready_words(src_lang), *project.to_adapt()])
                  if t not in present]
        if texts:
            try:
                failed = project.translate_texts(texts, translator, src_lang, a, redo={
                    t: "XUnity cache line to be corrected" for t, v in cache.items()
                    if project.memory.get(t) == v})
            except interruption.Interrupted:
                if not test:  # those redone until now: written into the cache next time
                    corrections.mark_to_write(profile, {t: (old, project.memory[t]) for t, old in _changed_lines(
                        folder, a, before, project.memory, profile.get("missing_chars")).items() if t not in cache})
                log("  BepInEx and XUnity.AutoTranslator are already installed in the game: phrases that aren't "
                    "pre-translated will be translated while you play. 'Analyze and translate' completes the "
                    "pre-translation, 'Restore originals' removes them.")
                raise
        translations = {t: project.memory[t] for t in texts if t in project.memory}
    else:
        translations = dict(project.memory)
        texts = list(translations)
    # the lines to fix are rewritten only with a new translation that does not have the same problems
    game_names = project.active_names(list(cache))
    substitute = {t: v for t, v in cache.items() if isinstance(translations.get(t), str) and translations[t] != v
                   and not adapter_unity.check_xunity_cache({t: translations[t]}, src_lang, a, game_names)}
    if network and not test:  # and those whose saved translation was redone (e.g. with the user's glossary)
        for t, old in _changed_lines(folder, a, before, translations, profile.get("missing_chars")).items():
            substitute.setdefault(t, old)
    if adapter_unity.live_translator(folder) == "google" and not adapter_unity.google_free():
        # Google blocked the requests during the pre-translation: XUnity must not keep trying while the game is played
        adapter_unity.configure(folder, src_lang, a, url=None, google=False)
        log("  ! Google has just paused requests: XUnity will not use it for new phrases")
    live, note = _live(folder, profile, local)
    log("  New phrases while playing: %s" % LIVE.get(live, live))
    actions = {"no_translator": ["install_local"], "plugin_none": ["create_report"]}.get(note, [])
    incomplete_note = ("%d phrases are not pre-translated: %s." % (failed, "they will be translated as you play"
                                                           if live in ("local", "online", "ai", "google") else
                                                           "they will stay untranslated")) if failed else ""

    def _unity_outcome():
        _write_outcome(outcome, project, texts, True, "unity", live, incomplete_note, actions)
        if outcome is not None:
            outcome["outcome"].extra.update(dict(_writing_extra(profile), **({"live_note": note} if note else {})))

    if test:
        log("  (offline test: fake translations don't get cached by XUnity)")
        _unity_outcome()
        return src_lang
    info = adapter_unity.analyze(folder)
    if adapter_unity.is_running(folder, info["exe"]):
        log("  ! The game was opened in the meantime: close it and press 'Reapply' (the translations are already "
            "saved).")
        _mark(outcome, "GAME_OPEN", "The game was opened while I was working: BepInEx and XUnity are installed, but "
                                       "the pre-translated phrases are not in the game yet.",
              engine="unity", written=True, live=live, actions=["close_game", "reapply"])
        return src_lang
    # the fixes made with "Fix translations" (also the re-translations asked there): their lines are written now,
    # with the game closed, in place of the previous ones (see corrections.to_write_path)
    pending = corrections.to_write(profile)
    current_count = adapter_unity.xunity_cache_entries(folder, a) if pending else {}
    for t, d in pending.items():
        translations[t] = d["value"]
        present_value = current_count.get(t)
        substitute.pop(t, None)
        if present_value is not None and present_value != d["value"] and d.get("before") in (None, present_value):
            substitute[t] = present_value
        # otherwise: line changed after the fix (by hand in the file?), it stays as is
    counts = {}
    excluded = profile.get("missing_chars")  # letters the game's fonts lack: adapted in the cache
    new_lines = adapter_unity.write_xunity_cache(folder, a, translations, log, substitute=substitute,
                                              counts=counts, excluded=excluded)
    log("  Pre-translation: %d phrases added to the XUnity cache (already present: %d)"
        % (new_lines, len(translations) - new_lines))
    if any(v.get("format") in ("unity-tables", "unity-assets") for v in project.profile.get("file", [])):
        log("  Text tables inside the game:")
        project.apply()
    written_texts = 0
    if pending:
        after = adapter_unity.xunity_cache_entries(folder, a)
        # (a fix with a letter the fonts lack is written adapted: it counts as written that way too)
        written_texts = sum(1 for t, d in pending.items()
                      if after.get(t) in written_forms(d["value"], excluded, a))
        log("  Fixes made in 'Fix translations': %d written to the XUnity cache%s" % (
            written_texts, ", %d left as they were (the line was changed after the fix)"
            % (len(pending) - written_texts) if written_texts < len(pending) else ""))
        try:
            corrections.written_texts(profile, list(pending))
        except OSError as e:  # already in the cache: next time they are rewritten the same (no harm)
            log("  ! List of fixes to write not updated (%s)" % e)
    replaced = max(0, counts.get("replaced", 0) - sum(1 for t in pending if t in substitute))
    if cache or replaced:
        same = sum(1 for t in cache if t not in substitute)
        log("  XUnity cache: %d lines fixed with a new translation%s" % (
            replaced, ", %d remain as they were (no better translation for now)" % same if same else ""))
    _unity_outcome()
    if outcome is not None and replaced:
        outcome["outcome"].extra["cache_fixed"] = replaced
    if outcome is not None and written_texts:
        outcome["outcome"].extra["fixes_written"] = written_texts
    if failed:
        log(DETAIL + "  ! Incomplete pre-translation: %d phrases %s." % (failed, "they will be translated as you play"
                                                             if live != "none" else "they stay untranslated"))
        _after_attempts(outcome, log)
        return False
    return src_lang


def _changed_lines(folder, a, before, translations, excluded):
    """{original: translation in the cache} of the XUnity cache lines that still have the translation PatchSmith had
    saved before ('before'), for the texts that have a new one now: a line changed by hand is not one of them.
    excluded: the letters the game's fonts lack, adapted in the cache."""
    changed = {t: v for t, v in before.items() if isinstance(v, str) and v and translations.get(t) not in (None, v)}
    entries = adapter_unity.xunity_cache_entries(folder, a) if changed else {}
    return {t: entries[t] for t, v in changed.items()
            if t in entries and entries[t] in written_forms(v, excluded, a)}


def write_unity_fixes(profile, log=print):
    """Unity, with the game closed: the XUnity cache lines still to write (fixes from "Fix translations" saved with the
    game open, see corrections.to_write_path) written now, without reinstalling anything, with the same rules as
    unity_full: a line changed after the fix (by hand in the file) stays as it is, the letters the game's fonts
    lack are adapted. Used by the after-play check. Returns (written, how many were waiting)."""
    from . import corrections
    pending = corrections.to_write(profile)
    if not pending:
        return 0, 0
    folder, a = profile["game_folder"], profile["target_language"]
    current_count = adapter_unity.xunity_cache_entries(folder, a)
    translations, substitute = {}, {}
    for t, d in pending.items():
        translations[t] = d["value"]
        present_value = current_count.get(t)
        if present_value is not None and present_value != d["value"] and d.get("before") in (None, present_value):
            substitute[t] = present_value
    excluded = profile.get("missing_chars")
    adapter_unity.write_xunity_cache(folder, a, translations, log, substitute=substitute, excluded=excluded)
    after = adapter_unity.xunity_cache_entries(folder, a)
    written_texts = sum(1 for t, d in pending.items()
                  if after.get(t) in written_forms(d["value"], excluded, a))
    corrections.written_texts(profile, list(pending))
    return written_texts, len(pending)


def _cache_lines_to_redo(folder, a, src_lang, project, log):
    """{original: translation in the cache} of the XUnity cache lines to fix (read-only):
    - those that adapter_unity.check_xunity_cache reports (identical to the original with several words, in
      another language, different line breaks or placeholders, a translated game name);
    - the provisional answers of the live translator (journal: 'relaxed', 'rejected', 'deferred'), which XUnity
      saved as they were.
    Only those written by PatchSmith: the translation in the cache is the one from the translation memory, the machine
    translations or the journal. Lines changed by hand (or written by others) are never touched."""
    entries = adapter_unity.xunity_cache_entries(folder, a)
    if not entries or src_lang == language.AUTO:
        return {}
    our_translations, provisional = our_values(project.profile, project.memory, project._read_machine())
    flagged = adapter_unity.check_xunity_cache(entries, src_lang, project.profile["target_language"],
                                                     project.active_names(list(entries)))
    for t, response in provisional.items():
        if entries.get(t) == response and t not in flagged:
            flagged[t] = (response, ["translated while you were playing, without all the checks"])
    to_redo = {t: v for t, (v, _) in flagged.items() if v in our_translations.get(t, ())}
    if flagged:
        example = next(iter(to_redo or flagged))
        log(DETAIL + "  XUnity cache: %d lines to fix (e.g. %r: %s); %d were written by PatchSmith and get replaced "
                     "with a new translation, the others (changed by hand or written by others) stay as they are"
            % (len(flagged), example[:50], ", ".join(flagged[example][1]), len(to_redo)))
    return to_redo


def our_values(profile, memory, machine):
    """({original: {translations written by PatchSmith}}, {original: provisional answer from the journal}) to
    recognize the XUnity cache lines written by PatchSmith (the others, changed by hand or written by others, are not
    touched): the translation memory, the machine translations, the live translator's answers (journal), also with
    the characters the game's fonts lack already adapted (profile["missing_chars"]). Read-only."""
    from .xunity_service import read_journal
    excluded = set(profile.get("missing_chars") or "")
    a = profile.get("target_language") or "it"
    our_translations, provisional = {}, {}

    def add(t, v):
        our_translations.setdefault(t, set()).update(written_forms(v, excluded, a))
    for store in (memory, machine):
        for t, v in (store or {}).items():
            if isinstance(v, str):
                add(t, v)
    for line in read_journal(profile["name"]):
        response = line.get("response")
        if not isinstance(response, str):
            continue
        add(line["text"], response)
        if line.get("outcome") == "ok":
            provisional.pop(line["text"], None)  # translated properly later
        else:
            provisional[line["text"]] = response
    return our_translations, provisional


def _extra_attempts(project):
    """For the outcome: the texts left without a translation even after the new automatic rounds (Project._recover),
    the saved translations redone and the fixes made by hand that cannot be written into the game."""
    extra = {}
    if project.last_failed:
        extra["retried"] = len(project.last_failed)
    if project.redone:
        extra["redone"] = project.redone
    problems = project.problems()
    by_hand = [t for t, v in problems.items() if v.get("where") == "game" and not v.get("is_machine")]
    if by_hand:
        extra["hand_fixes_discarded"] = len(by_hand)
    if getattr(project, "shortened", 0):
        extra["shortened"] = project.shortened
    if getattr(project, "long_noted", 0):  # (only those of this operation: the others are already in the list)
        extra["too_long"] = project.long_noted
    if getattr(project, "_font_adapted", 0):
        extra["font_adapted"] = project._font_adapted
    if getattr(project, "received", None):
        extra["received"] = project.received
    if _typed_note(project):
        extra["typed"] = _typed_note(project)
    return extra


def _typed_note(project):
    """What the player has to know of a game that asks to type a word (see typed_words), or ""."""
    known = getattr(project, "profile", {}).get("typed_words")
    return NOTE_TYPED % language.label(project.origin or project.source_language()) if known else ""


def _log_typed(project, log):
    if _typed_note(project):
        log("  " + _typed_note(project))
        log(DETAIL + "  Words to type: %s; texts that say them: %d" % (
            ", ".join(project.profile["typed_words"]["words"]), len(project.profile["typed_words"]["kept"])))


def _after_attempts(outcome, log):
    """In place of the old 'rilancia' (which repeated the same requests to the translator, with the same answers): what
    PatchSmith has already tried on its own and what is still needed."""
    extra = getattr((outcome or {}).get("outcome"), "extra", None) or {}
    if extra.get("retried"):
        log("  %d texts are still untranslated even after the new automatic attempts (separate phrases, different "
            "parameters): you can see them with 'Show remaining', and at the next 'Analyze and translate' I'll retry "
            "them with new parameters. A saved translation that isn't right can be fixed with 'Fix translations'."
            % extra["retried"])
    if extra.get("hand_fixes_discarded"):
        log("  %d translations you fixed by hand can't be written to the game (the reason is above): fix them with "
            "'Fix translations'." % extra["hand_fixes_discarded"])


def _live(folder, profile, local):
    """(who translates the new sentences while the game is played, note) for the outcome. The first is 'local' or
    'online' (PatchSmith's translator with the local translator, or only with the online ones), 'ai' (PatchSmith's
    translator with the user's AI service), 'google' (XUnity on its own), 'none', None (XUnity not installed).
    The note (outcome.LIVE_NOTES) explains the cases to fix: 'no_translator' (no translator available now),
    'plugin_google'/'plugin_none' (the plugin that starts PatchSmith's translator could not be prepared)."""
    from . import xunity_service
    kind = adapter_unity.live_translator(folder)
    if kind == "service":
        names = xunity_service.expected_translators(profile)
        if not names:
            return "none", "no_translator"
        return ("ai" if "ai" in names else "local" if "local" in names else "online"), None
    if local and kind in ("google", "none"):  # PatchSmith's translator was wanted, but the plugin is not there
        return kind, "plugin_" + kind
    return kind, None


def memory_file(folder, dest_lang=None):
    """Path of the game's translations file, without opening it (so it opens even if it is broken)."""
    path = find_profile(folder)
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            profile = legacy.load(f)
    except (OSError, ValueError):
        return None
    if dest_lang:
        profile = dict(profile, target_language=dest_lang)
    if profile.get("engine") == "unity":
        return adapter_unity.translations_file(profile["game_folder"], profile["name"],
                                               profile["target_language"])
    return memory_path(profile)


# --- checks before starting ------------------------------------------------------------------------------------

# a problem found before a long operation: code, message for the player, proposed action, data
Preflight = collections.namedtuple("Preflight", "code message action data")
PREFLIGHT_CODES = ("GAME_OPEN", "LANGUAGE", "READ_ONLY", "DISK_SPACE", "MAY_BE_IGNORED", "WRITING",
                   "TRANSLATOR_PAUSED", "SAME_GAME")
GAME_SPACE = 500 * 1024 * 1024  # free on the game's disk to translate or reapply (backups, BepInEx, pak...)
DATA_SPACE = 100 * 1024 * 1024  # free on the disk of PatchSmith's data (translation memory, game profiles, logs)
_WHAT = {"translate": "translate it", "try": "translate it", "reapply": "reapply the translations",
         "restore": "restore the original files"}


def check_writable(folder):
    """None if the folder can be written to (with a test file, removed right away), otherwise the error (OSError)."""
    test = os.path.join(folder, ".patchsmith-prova-scrittura-%d.tmp" % os.getpid())
    try:
        with open(test, "wb") as f:
            f.write(b"patchsmith")
    except OSError as e:
        return e
    finally:
        try:
            os.remove(test)
        except OSError:
            pass
    return None


def _in_program_files(folder):
    """True if the folder is inside Program Files (C:\\Programmi on Italian Windows), which Windows protects."""
    for env_var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = os.environ.get(env_var)
        if root and _inside(folder, root):
            return True
    return False


def _read_only_message(folder, error):
    if not isinstance(error, PermissionError):
        return ("I can't write to the game's folder (%s): %s. Make sure the disk isn't full or read-only, then try "
                "again." % (folder, error.strerror or error))
    text = "I can't write to the game's folder (%s): Windows is denying access.\n\n" % folder
    if _in_program_files(folder):
        text += ("The game is in the Program Files folder, which Windows protects. You can move it to another folder "
                 "(with Steam: game Properties > Installed Files > Move install folder, to a library outside Program "
                 "Files), or close PatchSmith and reopen it as administrator (right-click > Run as administrator).")
    else:
        text += ("Usually, Windows' \"Controlled Folder Access\" (Windows Security > Virus & threat protection > "
                 "Ransomware protection) or your antivirus software will block it. You can allow Python in these "
                 "settings, or close PatchSmith and reopen it as an administrator "
                 "(right-click > Run as administrator).")
    return text + "\n\nI haven't touched anything."


def _readable_size(byte):
    return "%.1f GB" % (byte / 1024 ** 3) if byte >= 1024 ** 3 else "%d MB" % (byte // 1024 ** 2)


def _looks_like_code(code):
    return bool(re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,4})?", code or ""))


def _language_problems(src_lang, a):
    """The problems of the chosen languages (From/To): unknown, a code not in the list, the same language."""
    output = []
    for field_label, code in (("From (in-game language)", src_lang), ("To (translation language)", a)):
        if code is None or code in language.NAMES or (code == language.AUTO and field_label.startswith("From")):
            continue
        if _looks_like_code(code):
            output.append(Preflight(
                "LANGUAGE", "The language in %s is the code \"%s\", which is not in the list. If it's a valid Google "
                          "Translate code, you can continue; otherwise, choose a language from the list."
                          % (field_label, code), "continue",
                {"code": code}))
        else:
            output.append(Preflight(
                "LANGUAGE",
                "I don't recognize the language in %s: \"%s\". Please choose a language from the list%s." % (
                    field_label, code, ' or "Detect automatically"' if field_label.startswith("From") else ""),
                None, {"code": code}))
    if not output and src_lang and a and src_lang != language.AUTO and language.same_language(src_lang, a):
        output.append(Preflight(
            "LANGUAGE", "From and To are the same language (%s): there's nothing to translate. In From, choose the "
                      "game's language, or \"Detect automatically\"." % language.already_label(src_lang, a), None,
            {"code": a}))
    return output


def preflight_checks(folder, backend=None, operation="translate", src_lang=None, a=None):
    """Quick checks before a long operation (operation: translate, try, reapply, restore), so as not to discover a
    problem after minutes or hours of work. Returns [Preflight(code, message, action, data)] in the order in
    which to show them (empty: it can start):
    - GAME_OPEN (action 'retry'): a program from the game folder is open;
    - LANGUAGE (translate only; None, or 'continue' for a code not in the list): From/To languages unknown or the
      same;
    - READ_ONLY (None): the game folder cannot be written to (Program Files, controlled access, antivirus);
    - DISK_SPACE (translate and reapply; 'continue'): little space on the game's disk or on the one of PatchSmith's
      data;
    - MAY_BE_IGNORED (translate only, the first time; 'continue'): an Unreal game that may not load the translation
      (adapter_unreal.may_ignore_pak);
    - WRITING (translate only; 'continue'): the engine can't write this language (letter_by_letter);
    - TRANSLATOR_PAUSED (translate only; 'use_local' or 'install_local'): the chosen online translator is paused
      after a block (Limiter.pause);
    - SAME_GAME (translate only, folder without a game profile; 'reuse'): the same game is already translated in
      another folder (copied, moved, reinstalled); data: what same_games says.
    The local translator still to be installed is not one of them: the game is read first (see _translator).
    Reads only, except for a test file written and removed right away in the game folder. With the test translator
    ('fake') no translator checks. None at all in a folder with several games: the operation itself refuses it."""
    folder = _own_folder(os.path.abspath(folder))
    output = []
    if operation in ("translate", "try") and _several_games(folder):
        return output
    try:
        path = find_profile(folder)
        registered = _read_profile(path).get("game_folder") if path else None
    except (OSError, ValueError, AttributeError):
        path = registered = None
    folders = list(dict.fromkeys(os.path.abspath(d) for d in (folder, registered) if d and os.path.isdir(d)))
    for d in folders:
        try:
            is_open = system.game_open(d)
        except system.SysError:
            is_open = False  # unknown: the operation's own checks will tell
        if is_open:
            output.append(Preflight("GAME_OPEN", "The game is open: close it and press \"Try again\". While it's "
                                                    "open, I can't %s." % _WHAT.get(operation, "work on its files"),
                                      "retry", {"folder": d}))
            break
    if operation in ("translate", "try"):
        output += _language_problems(src_lang, a)
    if operation == "try":  # (it writes nothing)
        return output
    where = registered if registered and os.path.isdir(registered) else (adapter_unity.find_root(folder) or folder)
    error = check_writable(where)
    if error is not None:
        output.append(Preflight("READ_ONLY", _read_only_message(where, error), None,
                                  {"folder": where, "error": str(error)}))
    if operation in ("translate", "reapply"):
        data = adapter_gamemaker.data_file(where)  # (GameMaker: its data file is copied, and written again)
        # (a packed web game: its archive is written again next to the old one)
        needed = max(GAME_SPACE, 2 * os.path.getsize(data) if data else 0, archive.disk_space(where))
        for disk, minimum, text in ((where, needed, "On the game's disk (%s) only %s is free: PatchSmith saves a "
                                                    "copy of the original files and adds its own files"),
                                     (data_folder(), DATA_SPACE, "On the disk where PatchSmith saves the translations "
                                                                 "(%s) only %s is free")):
            existing = disk
            while existing and not os.path.isdir(existing) and os.path.dirname(existing) != existing:
                existing = os.path.dirname(existing)  # (the data folder may not exist yet)
            try:
                free_bytes = shutil.disk_usage(existing).free
            except (OSError, ValueError):
                continue
            if free_bytes < minimum:
                units = os.path.splitdrive(os.path.abspath(existing))[0] or existing
                output.append(Preflight("DISK_SPACE", (text % (units, _readable_size(free_bytes)))
                                        + ". With a full disk the operation would stop halfway: free up some space "
                                          "and try again, or continue anyway.",
                                        "continue",
                                        {"folder": existing, "free_bytes": free_bytes}))
    if operation == "translate" and not adapter_unreal.manifest_present(where) and \
            adapter_unreal.may_ignore_pak(where):
        output.append(Preflight("MAY_BE_IGNORED", MAY_BE_IGNORED, "continue", {"folder": where}))
    if operation == "translate" and letter_by_letter(where, a):
        output.append(Preflight("WRITING", LETTER_BY_LETTER % language.label(a) + "\n\n" + "Shall I translate it all "
                                "the same?", "continue", {"folder": where}))
    if operation == "translate" and backend not in (None, "fake"):
        from . import ai_service, ollama
        from .limiter import NAMES, Limiter
        try:
            local_ready = ollama.state() == "ready"
        except OSError:
            local_ready = False
        if backend in NAMES:
            try:
                pause = ai_service.paused() if backend == "ai" else Limiter(backend, log=None).pause()
            except (OSError, ValueError, TypeError, AttributeError):
                pause = None
            if pause:
                output.append(Preflight(
                    "TRANSLATOR_PAUSED", "%s\n\nThe local translator has no limitations or restrictions: %s\n\nIf "
                                           "you continue with %s, I will only use the saved translations: new texts "
                                           "will remain in the original language." % (
                        pause,
                        "would you like to use it?" if local_ready
                        else "it downloads only once and then translates even "
                             "without internet. Do you want to install it?",
                        NAMES[backend]),
                    "use_local" if local_ready else "install_local", {"translator": backend}))
    if operation == "translate" and not path:
        try:
            similar = same_games(folder, a, test=backend == "fake")
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            similar = []
        if similar:
            s = similar[0]
            found = ("This folder doesn't have any translations yet, but it seems to be the same game as \"%s\", which "
                     "was in %s and is already translated: %d saved texts. That folder no longer exists (was the game "
                     "moved?): its profile now uses this one." if s["moved"] else
                     "This folder doesn't have any translations yet, but it seems to be the same game as \"%s\", in "
                     "%s, which is already translated: %d saved texts.") % (s["name"], s["folder"], s["texts"])
            output.append(Preflight(
                "SAME_GAME", found + "\n\nShall I reuse its translations? That way I don't translate it from scratch: "
                                     "I only translate the missing texts.", "reuse", s))
    return output
