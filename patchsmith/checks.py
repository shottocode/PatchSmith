"""After-play check: what the game left behind since the last time PatchSmith wrote to it, and the safe fixes made
on their own. It starts on its own when PatchSmith opens (for games with new signals), with the "Re-translate"
button (the lines to redo) and from the command line ("check" command).

Signals read (read only):
- Unity: the Crash_* folders in %TEMP%\\<company>\\<product>\\Crashes, Player.log and Player-prev.log in
  %USERPROFILE%\\AppData\\LocalLow\\<company>\\<product> (company and product from <game>_Data/app.info),
  BepInEx/LogOutput.log, the configuration of BepInEx, of XUnity and of PatchSmith's translator, the state written by
  the plugin, the journal of the lines translated while playing (xunity_service) and the log of the live translator.
  The LocalLow and %TEMP% folders are the same for all copies of a game: a log counts only if it belongs to THIS
  copy (the game's path written inside it: "Mono path[0]" or "Symbol-SearchPath");
- games with translated files (GameMaker, web, Unity Localization...): the fingerprints of the files
  (.patchsmith-info) and, for GameMaker's added language, the language in the options saved by the game;
- Unreal: PatchSmith's pak and the game's log (%LOCALAPPDATA%\\<Project>\\Saved\\Logs); XNA: the satellites;
- Ren'Py: PatchSmith's scripts and the errors the engine writes next to the executable (traceback.txt, errors.txt);
- the other engines: the crashes in the Windows Application log (events 1000 and 1026 of the game's executable).
Only the signals that arrived after PatchSmith's last write to the game count (installation, Reapply, a fix made by
this check).

Rules for automatic fixes (Problem.safe):
- only with the game closed (system.game_open): with the game open they are postponed to the next check;
- only once per signal: every attempt is kept in profiles/<name>.controllo.json (not <name>.stato.json, which
  project.py deletes as a file of versions 0.1-0.2); if the problem comes back, it stays "to do";
- reversible: they change only PatchSmith's files (BepInEx and XUnity configuration, plugin, translation cache,
  translation memory) or put back the saved translations (like "Reapply"); "Restore originals" removes everything
  as always;
- never the game's saves;
- every result goes into the log and the outcome (as_outcome: outcome.Outcome with the list of problems).
Fixes that remove the translation (the game crashes even after the fix) or that need a choice (new texts to
translate after an update) do not start on their own: they stay "to do", with the right button.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from . import (__version__, adapter_gettext, adapter_godot, adapter_renpy, adapter_unity, adapter_unreal, adapter_xna,
               archive, components, godot_texts, shared_file, interruption)
from . import language, legacy, system
from .adapter_webjson import write_atomic
from .ai_service import Declined
from .backend import BackendError, create_backend
from .outcome import Outcome
from .project import INFO_SUFFIXES, _has_tag, _hash_file, read_info, memory_path

STATE_SUFFIX = ".controllo.json"  # profiles/<name>.controllo.json (automatic.list_profiles skips it)
SEVERITIES = ("error", "warning", "info")
# state of a problem after the check: fixed on its own, fix failed, fix already tried for the same signal (the
# problem came back), postponed (game open), to do (the user is needed), to fix (read only: it would be fixed on its
# own), just to know
STATES = ("found", "fixed", "failed", "already_tried", "postponed", "to_do", "to_fix", "info")
MAX_BYTES = 2 * 1024 * 1024  # at most this much of each log is read (the start and the end)
MAX_HEAD = 256 * 1024  # the start of a large log (startup of Unity and BepInEx)
MAX_SAVED_ATTEMPTS = 20  # attempts kept for each fix
CLOSE_TIMES = 10  # seconds: files written so close to PatchSmith's last write don't say which came first
MAX_SENTENCES = 200  # journal lines re-translated per check ("Analyze and translate" retries the others)
EVENT_DAYS = 30  # crashes in the Windows log: at most from these last days
XUNITY_SIGNALS = (  # (expression, what it means) in the Unity and BepInEx logs
    (r"consecutive errors occurred\. Shutting down", "turned off due to too many errors"),
    (r"Failed: '", "untranslated phrases"),
    (r"SPAM DETECTED", "blocked by XUnity's anti-spam filter"),
    (r"GoogleTranslateEndpointV2", "Google error"),
)
MOD_STACK = ("BepInEx", "HarmonyX", "Harmony", "XUnity", "PatchSmith", "MonoMod")
KEY_DESCRIPTIONS = {  # keys of the XUnity and BepInEx configuration, in words for the player
    "Endpoint": "who translates new phrases", "FallbackEndpoint": "who translates new phrases",
    "Url": "who translates new phrases", "EnableShortDelay": "limits for new phrases",
    "DisableSpamChecks": "limits for new phrases", "MaxCharactersPerTranslation": "limits for new phrases",
    "EnableBatching": "limits for new phrases", "Language": "languages", "FromLanguage": "languages",
    "EnableIMGUI": "texts drawn by the game (IMGUI)", "EnableTextMesh": "texts placed in the game world (TextMesh)",
    "EnableTextPathLogging": "XUnity test options",
    "EnableTranslationHelper": "XUnity test options", "CopyToClipboard": "XUnity test options",
    "Type": "starting BepInEx (Unity 6)", "WriteUnityLog": "log of letters missing from the game's fonts",
}
PLUGIN_OUTCOMES = {"cfg-missing": "its configuration file is missing",
                "patchsmith-missing": "PatchSmith is no longer where it used to be",
                "python-missing": "Python is no longer where it used to be", "error": "didn't start"}


class CheckError(Exception):
    """A fix that cannot be made: the message is for the player."""


@dataclass
class Problem:
    """code: the type (e.g. STARTUP_CRASH, LIVE, RESTORED_BY_GAME). severity: error/warning/info. message:
    a sentence for the player. remedy: the fix (function without arguments; returns a sentence, (success, sentence) or
    (success, sentence, action to offer if it is still to do)), or None. safe: the fix starts on its own (with the
    game closed, once per signal). signal: what found it (a crash folder, a log with its date...): the same fix for
    the same signal is not repeated. action: the interface button if it is still to do (outcome.ACTIONS). key: fixes
    with the same key are made only once (e.g. 'reconfigure' fixes configuration, version and live translator
    together). state and detail: how it went (STATES)."""
    code: str
    severity: str
    message: str
    remedy: object = None
    safe: bool = False
    signal: str = ""
    action: str = None
    key: str = None
    state: str = "found"
    detail: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self):
        output = {"code": self.code, "severity": self.severity, "message": self.message, "safe": self.safe,
                  "signal": self.signal, "action": self.action, "state": self.state, "detail": self.detail}
        if self.extra.get("sentences"):  # lines to re-translate (the "Re-translate N lines" button)
            output["sentences"] = self.extra["sentences"]
        return output


# --- check state (profiles/<name>.controllo.json) --------------------------------------------------------

def state_path(profile_path):
    return os.path.splitext(os.path.abspath(profile_path))[0] + STATE_SUFFIX


def read_state(profile_path):
    """{last_check, seen: {signal: value}, remedies: {key: [{signal, when, ts, success, detail}]}, started,
    journal_until, forced_entrypoint, last: {when, fixed_count, to_do, problems}}; empty if missing."""
    try:
        with open(state_path(profile_path), encoding="utf-8") as f:
            data = legacy.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(profile_path, state):
    p = state_path(profile_path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    write_atomic(p, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _when(instant):
    try:
        t = datetime.datetime.fromtimestamp(instant)
        return "%02d/%02d at %02d:%02d" % (t.day, t.month, t.hour, t.minute)
    except (OSError, OverflowError, ValueError, TypeError):
        return "?"


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except (OSError, TypeError, ValueError):
        return None


def _read(path, maximum=MAX_BYTES):
    """A log (text), or "" if it cannot be read. If it is larger than 'maximum', the start (MAX_HEAD: that is where
    "Mono path[0]" and "Chainloader startup complete" are) and the end (the last errors and the crash) are read: a
    long play session with many warnings must not look like a crash at startup, nor like a log of another copy of the
    game."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(0)
            if size <= maximum:
                data = f.read()
            else:
                head = f.read(min(MAX_HEAD, maximum // 2) // 2 * 2)
                start = size - (maximum - len(head))
                f.seek(start + start % 2)  # (even: UTF-16 logs stay readable)
                line_break = {b"\xff\xfe": b"\n\x00", b"\xfe\xff": b"\x00\n"}.get(head[:2], b"\n")
                data = head + line_break + f.read()
    except OSError:
        return ""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8-sig", "replace")


def _same(a, b):
    """True if the two paths are the same folder (case, slashes and trailing '/' do not matter)."""
    if not a or not b:
        return False
    return os.path.normcase(os.path.abspath(a)).rstrip("\\/") == os.path.normcase(os.path.abspath(b)).rstrip("\\/")


def _inside(child, parent):
    child = os.path.normcase(os.path.abspath(child))
    parent = os.path.normcase(os.path.abspath(parent)).rstrip("\\/")
    return child == parent or child.startswith(parent + os.sep)


def _version_tuple(version):
    try:
        return tuple(int(x) for x in str(version).split("."))
    except (TypeError, ValueError):
        return (0,)


# --- context of a check -----------------------------------------------------------------------------------

class _Context:
    def __init__(self, path, profile, state, log, apply, translator, retranslate=True, events=None):
        self.path = os.path.abspath(path)
        self.profile = profile
        self.name = profile.get("name") or os.path.splitext(os.path.basename(path))[0]
        self.title_text = os.path.basename(os.path.normpath(profile.get("game_folder") or "")) or self.name
        self.engine = profile.get("engine")
        # (a game profile without a folder must not become the current folder)
        self.folder = os.path.abspath(profile["game_folder"]) if profile.get("game_folder") else ""
        self.a = profile.get("target_language") or "it"
        self.state = state
        self.log = log
        self.apply = apply
        self.translator = translator
        self.retranslate = retranslate  # re-translate the journal's provisional lines now (see check)
        self.events = events  # Windows crashes already read (None: they are read if needed)
        self._is_open = None
        self.reference = 0.0
        self.journal_until = None  # up to where the live translator's journal has nothing left to redo

    def is_open(self):
        """True if the game is open (when in doubt it is considered open: better to postpone than to risk it)."""
        if self._is_open is None:
            try:
                self._is_open = bool(system.game_open(self.folder))
            except system.SysError:
                self._is_open = True
        return self._is_open

    def last_remedy(self):
        timestamps = [v.get("ts", 0) for entries in (self.state.get("remedies") or {}).values()
                 if isinstance(entries, list) for v in entries if isinstance(v, dict)]
        return max(timestamps, default=0.0)


def _read_profile(path):
    with open(path, encoding="utf-8") as f:
        data = legacy.load(f)
    if not isinstance(data, dict):
        raise ValueError("invalid profile")
    return data


# --- Unity: logs and crashes -------------------------------------------------------------------------------

def unity_logs(folder):
    """{'player': [Player.log, Player-prev.log], 'crash': Crashes folder, 'company', 'product'} of the Unity game
    (folders shared by all copies of the game), or {} without app.info."""
    from . import language_unity
    info = adapter_unity.analyze(folder)
    if not info.get("data_folder"):
        return {}
    company, product = language_unity.company_product(info["data_folder"])
    if not company or not product:
        return {}
    user = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    locallow = os.path.join(user, "AppData", "LocalLow", company, product)
    temp = os.environ.get("TEMP") or os.environ.get("TMP") or tempfile.gettempdir()
    return {"player": [os.path.join(locallow, n) for n in ("Player.log", "Player-prev.log")],
            "crash": os.path.join(temp, company, product, "Crashes"), "company": company, "product": product}


def of_this_copy(text, folder):
    """True if the Unity log belongs to this copy of the game, False if to another one, None if unknown. It looks at
    'Mono path[0]' (<game>/<exe>_Data/Managed), 'Discovering subsystems at path' (<game>/<exe>_Data/
    UnitySubsystems: also in IL2CPP games) or, in crash logs, 'Symbol-SearchPath'."""
    m = re.search(r"^Mono path\[0\] = '([^']*)'", text, re.M)
    if m:
        managed = m.group(1).replace("/", os.sep)
        return _same(os.path.dirname(os.path.dirname(managed)), folder)
    m = re.search(r"Discovering subsystems at path (.+?)[\\/]UnitySubsystems\s*$", text, re.M)
    if m:
        return _same(os.path.dirname(m.group(1).replace("/", os.sep)), folder)
    m = re.search(r"Symbol-SearchPath: '([^']*)'", text)
    if m:
        entries = [v for v in m.group(1).split(";") if v and v != "."]
        if entries:
            return any(_same(v, folder) for v in entries)
    return None


def unity_crash(logs):
    """[(folder name, time, path of the Player.log)] of the Unity crashes (all copies of the game)."""
    folder = logs.get("crash")
    try:
        names = sorted(os.listdir(folder)) if folder else []
    except OSError:
        return []
    output = []
    for name in names:
        d = os.path.join(folder, name)
        if not name.startswith("Crash_") or not os.path.isdir(d):
            continue
        log_file = os.path.join(d, "Player.log")
        instant = _mtime(log_file) or _mtime(d)
        if instant:
            output.append((name, instant, log_file))
    return output


# TextMeshPro writes to the Unity log every character that a font (with its fallback fonts) lacks: in the game a little
# box or a space appears in its place. Old versions: "Character with ASCII value of 232 was not found..."
_FONT_MISSING = re.compile(rb"Unicode value \\[uU]([0-9A-Fa-f]{4,8}) was not found in the \[([^\]\r\n]{0,200})\] "
                            rb"font asset")
_FONT_MISSING_OLD = re.compile(rb"Character with ASCII value of (\d{1,7}) was not found in the Font Asset")
MAX_MB_FONT_LOG = 256  # missing characters are searched for in at most these MB of a log (the whole file)


def missing_chars(paths):
    """{character: {font names}} of the characters TextMeshPro did not find in the game's fonts (Unity and BepInEx
    logs, read whole in pieces: the warnings can be in the middle of a large log). Read only."""
    found = {}
    for path in paths:
        try:
            with open(path, "rb") as f:
                tail, read_items = b"", 0
                while read_items < MAX_MB_FONT_LOG * 1024 * 1024:
                    piece = f.read(16 * 1024 * 1024)
                    if not piece:
                        break
                    read_items += len(piece)
                    data = tail + piece
                    tail = data[-512:]
                    if b"was not found in the" not in data:
                        continue
                    for m in _FONT_MISSING.finditer(data):
                        code, font = int(m.group(1), 16), m.group(2).decode("utf-8", "replace")
                        if 0x20 < code < 0x110000 and not 0xD800 <= code <= 0xDFFF and not chr(code).isspace():
                            found.setdefault(chr(code), set()).add(font)
                    for m in _FONT_MISSING_OLD.finditer(data):
                        code = int(m.group(1))
                        if 0x20 < code < 0x110000 and not 0xD800 <= code <= 0xDFFF:
                            found.setdefault(chr(code), set()).add("")
        except OSError:
            continue
    return found


def _player_logs(c):
    """[path] of the Unity Player.log files of this copy of the game written after PatchSmith's last write."""
    output = []
    try:
        logs = unity_logs(c.folder)
    except OSError:
        return output
    for p in logs.get("player", []):
        t = _mtime(p)
        if t and t > c.reference and of_this_copy(_read(p, MAX_HEAD), c.folder):
            output.append(p)
    return output


def _chars_list(chars):
    return ("%s and others" if len(chars) > 12 else "%s") % ", ".join("«%s»" % ch for ch in sorted(chars)[:12])


def _verify_font(c, logs):
    """Letters of the translations that the game's fonts cannot draw (TextMeshPro warnings in the logs): they are
    noted in the game profile (profile["missing_chars"]: from then on every translation written to the game
    adapts them, è -> e') and the ones already written are adapted at once: for XUnity the cache lines written by
    PatchSmith (those changed by hand stay), for Unity Localization with "Reapply". Characters that appear only in the
    game's texts (not in the translations) do not count. An unexpected error here (unreadable translation memory or
    cache) only ends up in the log: it must not hide the game's other problems (crashes, configuration)."""
    try:
        return _missing_letters(c, logs)
    except Exception as e:  # noqa: BLE001 - an extra check
        c.log("  ! Font letter check failed (%s: %s)" % (type(e).__name__, e))
        return []


def _missing_letters(c, logs):
    found = missing_chars(logs)
    if not found:
        return []
    already = set(c.profile.get("missing_chars") or "")
    all_ = already | set(found)

    def read_memory(path):  # (missing or corrupted: as if empty)
        try:
            data = shared_file.read_json(path)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    memory = read_memory(memory_path(c.profile))
    lines, by_hand = {}, 0
    if c.engine == "unity":
        from .auto import our_values
        from .characters import adapt_without
        _, a = _unity_languages(c)
        entries = adapter_unity.xunity_cache_entries(c.folder, a)
        our_translations = None
        for t, v in entries.items():
            if t in language.ENDONYMS or not any(ch in all_ for ch in v):
                continue
            if our_translations is None:
                machine = read_memory(memory_path(c.profile)[:-len(".json")] + ".automatiche.json")
                our_translations = our_values(c.profile, memory, machine)[0]
            new_value = adapt_without(v, all_, a, partly=True)
            if v in our_translations.get(t, ()) and new_value and new_value != v:
                lines[t] = (v, new_value)
            if t not in lines or any(ch in all_ for ch in new_value):
                by_hand += 1
        used = {ch for v in entries.values() for ch in v if ch in found}
    else:
        used = {ch for v in memory.values() if isinstance(v, str) for ch in v if ch in found}
    new_items = used - already
    if not lines and not new_items:
        return []  # only in the game's texts, or already adapted
    shown_chars = new_items or {ch for v, _ in lines.values() for ch in v if ch in all_}
    message = ("In the game, some letters of the translations don't show (a small square or a space appears instead): "
               "the game's fonts don't have %s. I'm replacing them in the translated phrases (e.g. è becomes e') and "
               "from now on the translations written to the game avoid them." % _chars_list(shown_chars))
    # whole sentences, singular and plural (pieces cannot be translated into the interface language)
    if by_hand == 1:
        message += (" One sentence with those letters can't be changed automatically (it was fixed by hand, or there "
                    'is no similar letter): fix it with "Fix translations".')
    elif by_hand:
        message += (" %d sentences with those letters can't be changed automatically (they were fixed by hand, or "
                    'there is no similar letter): fix them with "Fix translations".' % by_hand)
    return [Problem("MISSING_FONT_CHARS", "warning", message, remedy=lambda: _adapt_font(c, set(found), lines),
                     safe=True, signal="font:" + "".join(sorted(shown_chars | new_items)), key="font",
                     action="fix" if by_hand else "create_report",
                     detail="font without these characters: %s" % "; ".join(
                         "%s U+%04X in %s" % (ch, ord(ch), ", ".join(sorted(f for f in found[ch] if f)) or "?")
                         for ch in sorted(found)[:12]))]


def _adapt_font(c, chars, lines):
    """The fix for MISSING_FONT_CHARS: the characters in the game profile, then the translations already written
    adapted."""
    from . import scan
    profile = _read_profile(c.path)
    profile["missing_chars"] = "".join(sorted(set(profile.get("missing_chars") or "") | set(chars)))
    scan.save_json(c.path, profile)
    c.profile["missing_chars"] = profile["missing_chars"]
    if c.engine == "unity":
        _, a = _unity_languages(c)
        counts = {}
        adapter_unity.write_xunity_cache(c.folder, a, {t: new_value for t, (_, new_value) in lines.items()}, c.log,
                                          substitute={t: old_folder for t, (old_folder, _) in lines.items()},
                                          counts=counts)
        n = counts.get("replaced", 0)
        return True, ("a phrase from the cache adapted to the game's fonts" if n == 1 else
                      "%d phrases from the cache adapted to the game's fonts" % n)
    success, text = _reapply(c)
    return success, ("rewritten translations without the letters that fonts don't have (%s)"
                     % text) if success else text


def _windows_crash(c, since):
    """The game's crashes in the Windows Application log after 'since' (events already read or read now)."""
    try:
        events = c.events if c.events is not None else crash_events(since)
        return game_crash(c.folder, events, since)
    except Exception:  # noqa: BLE001 - the Windows log is just an extra clue
        return []


def _stack(text):
    """The part of the crash log after 'Crash!!!' (the call stack)."""
    i = text.find("Crash!!!")
    return text[i:] if i >= 0 else text


# --- Unity: the checks -----------------------------------------------------------------------------------

def _unity_languages(c):
    """(game language, target language) for XUnity: the one written in its configuration, otherwise the game
    profile's (English if it is 'auto')."""
    ini = adapter_unity.read_ini(os.path.join(c.folder, *adapter_unity.CONFIG_XUNITY.split("/")))
    src_lang = (ini.get("General") or {}).get("FromLanguage") or c.profile.get("source_language") or "en"
    if src_lang == language.AUTO:
        src_lang = "en"
    return src_lang, (ini.get("General") or {}).get("Language") or c.a


def _live_choice(profile):
    from .auto import LIVE_CHOICES
    return profile.get("live") if profile.get("live") in LIVE_CHOICES else "service"


def _reconfigure(c):
    """Fixes the Unity installation with the current code: missing files (from the components already downloaded),
    translator of new lines as the game profile wants (normally PatchSmith's: plugin and command redone),
    configuration of XUnity and BepInEx, version in the manifest. Like a part of "Reapply", without touching the
    translations."""
    from .auto import _live, note_font
    from .outcome import LIVE
    manifest = adapter_unity.read_manifest(c.folder)
    if manifest is None:
        raise CheckError("the list of files installed by PatchSmith is invalid")
    info = adapter_unity.analyze(c.folder)
    missing = [rel for rel in manifest["file"] if not os.path.exists(os.path.join(c.folder, *rel.split("/")))]
    packages = adapter_unity.package_names(info)
    if missing and not all(n in components.CATALOG and components.is_available(n) for n in packages):
        raise CheckError("to restore the missing files, the components must be downloaded: press 'Analyze and "
                         "translate'")
    choice = _live_choice(c.profile)
    local = c.path if choice == "service" else ("none" if choice == "none" else False)
    src_lang, a = _unity_languages(c)
    adapter_unity._update(c.folder, manifest, info, src_lang, a, c.log, local, c.name, download=False)
    note_font(c.path, c.profile)
    if c.state.get("forced_entrypoint"):
        adapter_unity.bepinex_entrypoint(c.folder, None, force=True)
    kind, note = _live(c.folder, c.profile, local)
    text = "new phrases while playing: %s" % LIVE.get(kind, kind or "none")
    if note == "no_translator":  # PatchSmith's translator is in the game, but right now it has no translators
        return False, ("the PatchSmith translator is ready in the game, but now it doesn't have a translator "
                       "available (the local one isn't installed, and the online ones are paused)"), "install_local"
    if choice == "service" and kind not in ("local", "online", "ai"):  # ("none": turned off by the player)
        return False, "I couldn't set up PatchSmith's translator in the game (%s)" % text
    return True, text


def _entrypoint(c):
    adapter_unity.bepinex_entrypoint(c.folder, None, force=True)
    c.state["forced_entrypoint"] = True
    return "BepInEx now starts when the game is ready (at the first MonoBehaviour)"


def _played_without_bepinex(c, manifest):
    """When the game was last played if BepInEx didn't start with it, otherwise None: Unity's log has a session of
    this copy, and nothing that is written with BepInEx came after PatchSmith's last write."""
    played = max((_mtime(p) or 0 for p in _player_logs(c)), default=0)
    if played < c.reference + CLOSE_TIMES:
        return None
    if any(not os.path.exists(os.path.join(c.folder, *rel.split("/"))) for rel in manifest["file"]):
        return None  # (MISSING_FILES says it)
    if adapter_unity.log_turned_off(c.folder):
        return None
    from .xunity_service import journal_path
    # (if its log is in use, BepInEx writes another one next to it: LogOutput.log.1)
    traces = glob.glob(os.path.join(glob.escape(os.path.join(c.folder, "BepInEx")), "LogOutput*")) + [
        os.path.join(c.folder, *adapter_unity.SERVICE_STATE.split("/")), journal_path(c.name)]
    if any((_mtime(p) or 0) > c.reference - CLOSE_TIMES for p in traces) or c.is_open():
        return None
    return played


def _not_started_message(c, manifest, played):
    return ("You played on %s, but BepInEx, the program that loads the translation, didn't start: the game stayed in "
            "its original language. Allow the game's folder in your antivirus, then start the game by opening %s in "
            "that folder. If nothing changes, create a report." % (_when(played), manifest.get("exe")))


def played_without_bepinex(profile_path):
    """What the check says if a Unity game was played but BepInEx didn't start (message, or None). Read only."""
    c = _Context(profile_path, _read_profile(profile_path), read_state(profile_path), None, False, None)
    manifest = adapter_unity.read_manifest(c.folder)
    if not manifest or manifest.get("in_progress"):
        return None
    c.reference = reference(c)
    played = _played_without_bepinex(c, manifest)
    return _not_started_message(c, manifest, played) if played else None


def _verify_unity(c):
    problems = []
    folder = c.folder
    manifest = adapter_unity.read_manifest(folder)
    if manifest is None:
        return [Problem("MANIFEST", "warning", "The file listing what PatchSmith installed in the game is not valid: "
                                               "to be safe, I won't fix anything automatically.",
                         action="create_report", signal="manifest")]
    if manifest.get("in_progress"):  # as for "Analyze and translate": a half-done installation does not fix itself
        return [Problem("INSTALL_INTERRUPTED", "error", "The translation installation was interrupted halfway: "
                                                              'press "Restore originals" and then "Analyze and '
                                                              'translate" to redo it.',
                         action="restore", signal="in_progress")]
    ref = c.reference
    logs = unity_logs(folder)
    bepinex_log_path = os.path.join(folder, *adapter_unity.BEPINEX_LOG.split("/"))
    t_log = _mtime(bepinex_log_path)
    log_text = _read(bepinex_log_path) if t_log and t_log > ref else ""
    info = adapter_unity.analyze(folder)
    il2cpp = info["backend"] == "il2cpp"

    # 0) BepInEx 6 (IL2CPP) could not prepare itself for the game: the game runs, without the translation
    if re.search(r"Unable to execute IL2CPP chainloader|Failed to generate Il2Cpp interop assemblies", log_text):
        why = (" (it can't read this game's version of Unity yet)" if "Unsupported metadata version" in log_text
               else "")
        if adapter_unity.to_renew(folder, manifest, info) and not adapter_unity.il2cpp_problem(info):
            problems.append(Problem(
                "BEPINEX_NOT_STARTED", "error", "In the last session BepInEx, the program that loads the translation, "
                                                "couldn't start in this game. PatchSmith now has a newer one: press "
                                                '"Analyze and translate" to replace it (the translations stay).',
                signal="bepinex-il2cpp:%d" % int(t_log), action="translate"))
        else:
            problems.append(Problem(
                "BEPINEX_NOT_STARTED", "error", "In the last session BepInEx, the program that loads the translation, "
                                                "couldn't start in this game%s: the game stays in its language. Press "
                                                '"Restore originals" to remove it and create a report.' % why,
                signal="bepinex-il2cpp:%d" % int(t_log), action="restore"))
        log_text = ""  # not a crash: the game started without it
    played = _played_without_bepinex(c, manifest)
    if played:  # (the same for Mono games: nothing loaded it)
        problems.append(Problem("BEPINEX_NOT_STARTED", "error", _not_started_message(c, manifest, played),
                                signal="bepinex-none:%d" % int(played), action="create_report"))

    # 1) crashes after PatchSmith's last write (only those of this copy of the game)
    recent = []
    for name, instant, log_file in unity_crash(logs):
        if instant <= ref:
            continue
        text = _read(log_file)
        if of_this_copy(text, folder):
            recent.append((instant, name, text))
    incomplete = bool(log_text.strip()) and "Chainloader startup complete" not in log_text and not c.is_open()
    # a real crash besides the incomplete log: also the Windows Application log (events 1000 and 1026)
    windows = _windows_crash(c, ref) if incomplete and not recent else []
    if recent or incomplete:
        most_recent = max(recent) if recent else None
        text = most_recent[2] if most_recent else log_text
        instant = most_recent[0] if most_recent else (max(e["instant"] for e in windows) if windows else t_log)
        when = _when(instant)
        repeats = "%d times, last on %s" % (len(recent), when) if len(recent) > 1 else "on %s" % when
        signature = "Chainloader:Start" in text and "Application:.cctor" in text
        signal = "crash:%s" % most_recent[1] if most_recent else "bepinex:%d" % int(t_log)
        forced = bool(c.state.get("forced_entrypoint"))  # already fixed once by a check
        # (starting later is a setting of BepInEx 5: not for IL2CPP games, where BepInEx 6 starts in its own way)
        if (signature or not most_recent) and not il2cpp and adapter_unity.current_entrypoint(folder) != "MonoBehaviour":
            problems.append(Problem(
                "STARTUP_CRASH", "error", "The game crashed at startup (%s) while BepInEx was loading, the program "
                                         "that loads the translation. This happens with some Unity games. I'll start "
                                         "it later, once the game is fully loaded." % repeats,
                remedy=lambda: _entrypoint(c), safe=True, signal=signal, action="restore"))
        elif (most_recent and (signature or any(k in _stack(text) for k in MOD_STACK))) or windows:
            # "does not accept mods" only with a real crash (Unity crash folder or Windows log) while BepInEx was
            # starting or with BepInEx in the stack: an incomplete log alone is not enough
            problems.append(Problem(
                "MOD_CRASH", "error", "The game closed suddenly (%s) and the cause seems to be BepInEx, the "
                                           "program that loads the translation%s: this game probably doesn't accept "
                                           'mods. Press "Restore originals" to play without the translation (the '
                                           "translations stay saved) and create a report." % (
                    repeats, ", even after the fix that makes it start later" if forced else ""),
                remedy=lambda: _remove_unity(c), safe=False, signal=signal, action="restore"))
        elif most_recent:
            problems.append(Problem(
                "CRASH", "warning", "The game closed suddenly (%s), but it doesn't seem to be the translation's fault. "
                                   'If it happens again, try "Restore originals" to see if it works without the '
                                   "translation." % repeats,
                signal=signal, action="restore"))
        else:
            # BepInEx already starts at the first MonoBehaviour and there is no trace of a crash: usually the game was
            # closed while loading. Just to know
            problems.append(Problem(
                "INCOMPLETE_STARTUP", "info", "In the last session (%s), BepInEx, the program that loads the "
                                            "translation, didn't fully start, but there's no sign of a crash: perhaps "
                                            "the game was closed while it was loading. If it closes on its own when "
                                            'you start it, press "Restore originals" and create a report.'
                % when, signal=signal))

    # 2) the translator of new lines stopped during the play session (XUnity: errors, anti-spam, Google)
    log_sources = []
    for log_file in logs.get("player", []):
        t = _mtime(log_file)
        if t and t > ref:
            text = _read(log_file)
            if of_this_copy(text, folder):
                log_sources.append((log_file, t, text))
    if log_text:
        log_sources.append((bepinex_log_path, t_log, log_text))
    found, failed, signals = set(), [], []
    for log_file, t, text in log_sources:
        for expression, meaning in XUNITY_SIGNALS:
            if re.search(expression, text):
                found.add(meaning)
                signals.append("%s@%d" % (os.path.basename(log_file), int(t)))
        failed += re.findall(r"Failed: '((?:[^'\\]|\\.){1,80})'", text)
    if found:
        kind = adapter_unity.live_translator(folder)
        count = ((' (one phrase left untranslated: "%s")' % failed[0]) if len(set(failed)) == 1 else
                  (' (%d phrases left untranslated, e.g. "%s")' % (len(set(failed)), failed[0]))) if failed else ""
        signal = "xunity:" + ",".join(sorted(set(signals)))
        if kind != "service" or "Google error" in found:
            problems.append(Problem(
                "TRANSLATOR_STOPPED", "warning", "During the last session, the translator for new phrases "
                                              "stopped (%s)%s. From now on PatchSmith translates the new phrases, "
                                              "with its translators and their pauses."
                % (", ".join(sorted(found)), count), remedy=lambda: _reconfigure(c), safe=True, signal=signal,
                key="reconfigure", action="create_report"))
        else:
            from . import xunity_service
            no_live = not xunity_service.expected_translators(c.profile)
            problems.append(Problem(
                "TRANSLATOR_STOPPED", "warning", "During the last session, PatchSmith's translator didn't translate "
                                              "some new phrases (%s)%s.%s" % (", ".join(sorted(found)), count,
                                                  " Currently, there is no translator available: please install the "
                                                  "local translator." if no_live else
                                                  " I'll retry them at the next \"Analyze " 'and translate".'),
                signal=signal, action="install_local" if no_live else None))

    # 2b) letters of the translations that the game's fonts cannot draw (TextMeshPro warnings)
    problems += _verify_font(c, [log_file for log_file, _, _ in log_sources])

    # 3) installed files that are missing (e.g. removed by the antivirus)
    missing = [rel for rel in manifest["file"] if not os.path.exists(os.path.join(folder, *rel.split("/")))]
    if missing:
        problems.append(Problem(
            "MISSING_FILES", "error", "%d translation files are missing from the game (e.g. %s): maybe the antivirus "
                                       "removed them. I'm putting them back." % (len(missing), missing[0]),
            remedy=lambda: _reconfigure(c), safe=True,
            signal="missing:%d:%s" % (len(missing), missing[0]), key="reconfigure", action="reapply"))

    # 4) PatchSmith's translator cannot start with the game (changed paths, state written by the plugin)
    faults = []
    if adapter_unity.service_installed(folder):
        cfg = adapter_unity.read_service_command(folder)
        program = cfg.get("Program")
        if not program or not os.path.exists(program):
            faults.append("Python is no longer where it used to be")
        m = re.search(r'-I "([^"]+)"', cfg.get("Arguments", ""))
        if not m or not os.path.exists(m.group(1)):
            faults.append("PatchSmith is no longer where it used to be")
        m = re.search(r'--(?:profile|profilo) "([^"]+)"', cfg.get("Arguments", ""))
        if not m or not _same(m.group(1), c.path):
            faults.append("the game profile has been updated")
    plugin_state = adapter_unity.read_service_state(folder)
    t_plugin = _mtime(os.path.join(folder, *adapter_unity.SERVICE_STATE.split("/")))
    if plugin_state and t_plugin and t_plugin > ref and plugin_state.get("Outcome", "started") != "started":
        faults.append("at the last game start %s"
                      % PLUGIN_OUTCOMES.get(plugin_state.get("Outcome"), "didn't start"))
    if faults:
        problems.append(Problem(
            "SERVICE", "warning", "The PatchSmith translator for new phrases cannot start with the game (%s): I'm "
                                  "going to prepare it again." % "; ".join(faults),
            remedy=lambda: _reconfigure(c), safe=True,
            signal="service:" + "|".join(faults), key="reconfigure", action="create_report"))

    # 4b) the plugin that writes Arabic, Hebrew and Hindi as they are read
    problems += _verify_writing(c, log_text)

    # 5) who translates new lines, configuration and the version of PatchSmith that wrote it
    problems += _verify_config(c, manifest)

    # 6) lines translated while playing: those with a provisional answer are re-translated, lost ones are saved
    problems += _verify_journal(c)

    # 6b) fixes from "Fix translations" saved with the game open and not yet written to the cache
    problems += _verify_fixes(c)

    # 7) the live translator did not start or had no translators (service log)
    problems += _verify_service_log(c)
    return problems


def _verify_writing(c, log_text):
    """For the languages that Unity cannot write (adapter_unity.needs_writing): PatchSmith's plugin must be in the
    game, and it must have started in the last session (log_text: BepInEx's log)."""
    a = _unity_languages(c)[1]
    if not adapter_unity.needs_writing(a):
        return []
    note = adapter_unity.writing_note(a)
    if not os.path.exists(os.path.join(c.folder, *adapter_unity.WRITING_PLUGIN.split("/"))):
        return [Problem("WRITING", "warning", "%s I'm adding the part of PatchSmith that does it." % note,
                        remedy=lambda: _reconfigure(c), safe=True, signal="writing:missing", key="reconfigure",
                        action="create_report")]
    if "Chainloader startup complete" in log_text and adapter_unity.WRITING_READY_WORDS not in log_text:
        return [Problem("WRITING", "warning", "%s The part of PatchSmith that does it didn't start in the last session."
                        % note, signal="writing:not-started", action="create_report")]
    return []


def _verify_config(c, manifest):
    problems = []
    folder = c.folder
    choice = _live_choice(c.profile)
    kind = adapter_unity.live_translator(folder)
    google = adapter_unity.google_free() and choice != "none"
    src_lang, a = _unity_languages(c)
    url = adapter_unity.service_url(folder) if choice == "service" else None
    expectations = adapter_unity._config_values(src_lang, a, adapter_unity.uses_imgui(folder), url, google,
                                                adapter_unity.uses_textmesh(folder),
                                                adapter_unity.fallback_font(folder, a),
                                                adapter_unity.quick_delay(folder))
    ini = adapter_unity.read_ini(os.path.join(folder, *adapter_unity.CONFIG_XUNITY.split("/")))
    mismatches = [(sec, k, (ini.get(sec) or {}).get(k), v) for sec, keys in expectations.items()
               for k, v in keys.items() if (ini.get(sec) or {}).get(k) != v]
    mismatched = (choice == "service" and kind != "service") or (choice == "google" and kind == "service") or \
        (choice == "none" and kind not in ("none", None))
    if mismatched:
        if choice == "none":
            where = "a translator still translates them, but you turned it off at the end of 'Analyze and translate'"
        elif kind == "google":
            where = "XUnity requests them from Google on its own, without PatchSmith's pauses"
            from .limiter import Limiter, until
            try:
                block = Limiter("google", log=None).current_block()
            except (OSError, ValueError, TypeError, AttributeError):
                block = None
            if block:
                where = ("XUnity requests them from Google on its own, without PatchSmith's pauses, but Google is "
                         "paused (blocked) %s: they stay untranslated"
                         % ("until you reactivate it" if block.get("disabled") else until(block["until"])))
        else:
            where = "nobody translates them (they stay untranslated)"
        problems.append(Problem(
            "LIVE", "warning", "New phrases while playing: %s. %s" % (
                where, "I'm passing them to the PatchSmith translator." if choice == "service" else
                "I'm turning off the translator, as you requested." if choice == "none" else
                "I'm handing them back to Google, as the game profile requires."),
            remedy=lambda: _reconfigure(c), safe=True, signal="live:%s" % kind, key="reconfigure",
            action="create_report"))
        mismatches = [d for d in mismatches
                      if d[0] not in ("Service", "Custom") and d[1] != "MaxCharactersPerTranslation"]
    unity_version = manifest.get("unity_version") or adapter_unity.analyze(folder).get("unity_version")
    try:
        unity6 = int(str(unity_version or "").split(".")[0]) >= 6000
    except ValueError:
        unity6 = False
    entrypoint = adapter_unity.current_entrypoint(folder)
    if (unity6 or c.state.get("forced_entrypoint")) and entrypoint != "MonoBehaviour" and \
            adapter_unity.analyze(folder)["backend"] != "il2cpp":  # (see adapter_unity.bepinex_entrypoint)
        mismatches.append(("Preloader.Entrypoint", "Type", entrypoint, "MonoBehaviour"))
    if not adapter_unity.unity_log_enabled(folder):  # (older installations: _update turns it on)
        mismatches.append(("Logging.Disk", "WriteUnityLog", (adapter_unity.read_ini(os.path.join(
            folder, *adapter_unity.CONFIG_BEPINEX.split("/"))).get("Logging.Disk") or {}).get("WriteUnityLog"),
            "true"))
    version = manifest.get("patchsmith_version")
    # another version, not only a previous one: with the first release the numbering restarted from 0.1.0 (the
    # development versions went up to 0.19.0), so a higher number can belong to an older version
    differs = _version_tuple(version) != _version_tuple(__version__)
    if mismatches:
        what = list(dict.fromkeys(KEY_DESCRIPTIONS.get(k, k) for _, k, _, _ in mismatches))
        # installed with another version: it is said here (the same fix also updates the version in the manifest),
        # without a second VERSION message for the same thing
        problems.append(Problem(
            "CONFIGURATION", "warning", "The translation settings in the game are incorrect (%s)%s: I'm going to fix "
                                        "them." % (", ".join(what),
                                                   ", because it was installed with a different version of PatchSmith%s"
                                                   % (" (%s)" % version if version else "") if differs else ""),
            remedy=lambda: _reconfigure(c), safe=True,
            signal="config:" + "|".join(sorted("%s.%s=%s" % (s, k, v) for s, k, v, _ in mismatches)),
            key="reconfigure", action="create_report",
            detail="; ".join("%s.%s: %s instead of %s" % (s, k, v, exp) for s, k, v, exp in mismatches)))
    elif differs:
        problems.append(Problem(
            "VERSION", "info", "The translation was installed with a different version of PatchSmith%s: updating the "
                                "configuration in the game to the current one."
                                % (" (%s)" % version if version else ""),
            remedy=lambda: _reconfigure(c), safe=True, signal="version:%s" % (version or "-"),
            key="reconfigure", action="reapply"))
    return problems


def _verify_journal(c):
    """The lines requested while playing (journal of the live translator) after the last check: those with a
    provisional answer (relaxed, refused, deferred) or without an answer (error, interrupted) are re-translated now
    and put into the XUnity cache (a provisional line is replaced only if it still has the journal's answer);
    those translated but missing from the translation memory (lost save) are put back."""
    from .xunity_service import read_journal
    until = c.state.get("journal_until") or ""
    lines = [r for r in read_journal(c.name) if str(r.get("ts", "")) > until]
    if not lines:
        return []
    up_to = max(str(r.get("ts", "")) for r in lines)
    def read_memory(path):  # (missing or corrupted: as if empty, Project fixes it when it saves it)
        try:
            data = shared_file.read_json(path)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    memory = read_memory(memory_path(c.profile))
    machine = read_memory(memory_path(c.profile)[:-len(".json")] + ".automatiche.json")
    lost, provisional = {}, {}
    from .project import _to_translate
    for r in lines:
        t = r["text"]
        if not _to_translate(t):  # only numbers, symbols and units ("$2,33k"): they stay as they are, nothing to redo
            continue
        if r.get("outcome") == "ok":
            provisional.pop(t, None)  # translated properly later
            # (not the pieces already in Italian that the service left as they were: they are not translations)
            if r.get("backend") not in ("memory", "shared", "already_translated", None) and \
                    isinstance(r.get("response"), str) and \
                    t not in memory and t not in machine:
                lost[t] = r["response"]
        elif not (isinstance(memory.get(t), str) and memory.get(t)):
            provisional[t] = r.get("response")
    for t in lost:
        provisional.pop(t, None)
    if not lost and not provisional:
        c.journal_until = up_to  # nothing to redo: next time it starts from here
        return []
    if provisional and not c.retranslate:
        # check at startup: re-translating them would mean loading the local translator or waiting for Google's
        # pauses with the window frozen. They stay to do, with the "Re-translate" button (or the next "Analyze and
        # translate"); the journal does not move forward, so the button's check finds them again. Lost lines are
        # saved at once (no translator needed)
        problems = [Problem("SENTENCES_TO_RETRANSLATE", "warning", "While you were playing, %d phrases were left "
                                                             "untranslated or translated without all the checks (e.g. "
                                                             '"%s"): press "Re-translate" to translate them now (the '
                                                             'next "Analyze and translate" also retries them).' % (
                                 len(provisional), " ".join(next(iter(provisional)).split())[:60]),
                             action="retranslate", signal="journal:%s" % up_to, extra={"sentences": len(provisional)})]
        if lost:
            problems.append(Problem("SENTENCES_TO_REDO", "info", "While you were playing, %d translated phrases hadn't "
                                                               "been saved: I've saved them now." % len(lost),
                                     remedy=lambda: _redo_sentences(c, {}, lost), safe=True,
                                     signal="journal-lost:%s" % up_to, key="LOST_SENTENCES"))
        return problems
    parts = []
    if provisional:
        parts.append('%d phrases were left untranslated or translated without all the checks (e.g. "%s"): translating '
                     "them again now" % (len(provisional), " ".join(next(iter(provisional)).split())[:60]))
    if lost:
        parts.append("%d translated phrases had not been saved: saving them" % len(lost))
    return [Problem("SENTENCES_TO_REDO", "info", "While you were playing, %s." % "; ".join(parts),
                     remedy=lambda: _redo_sentences(c, provisional, lost), safe=True,
                     signal="journal:%s" % up_to, action="translate", extra={"journal_until": up_to})]


def _verify_fixes(c):
    """Unity: the fixes made in "Fix translations" while the game was open wait in
    memory/<game>.<language>.da_scrivere.json (the XUnity cache lines are changed only with the game closed) until
    "Reapply" writes them: if nobody pressed it, the check writes them (with the game closed, once)."""
    from . import corrections
    try:
        pending = corrections.to_write(c.profile)
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if not pending:
        return []
    n = len(pending)
    fingerprint = _sha1(json.dumps(sorted((t, d["value"]) for t, d in pending.items()),
                                ensure_ascii=False).encode("utf-8"))[:12]

    def write():
        from .auto import write_unity_fixes
        written_texts, how_many = write_unity_fixes(c.profile, c.log)
        text = "%d written to the game" % written_texts
        if written_texts < how_many:
            text += (", one left as it was (the line had been changed after the fix)"
                      if how_many - written_texts == 1
                      else ", %d left as they were (the lines had been changed after the fix)"
                      % (how_many - written_texts))
        return True, text

    return [Problem(
        "PENDING_FIXES", "info",
        'One of your corrections made in "Fix translations" while the game was open was not in the game yet: writing '
        "it now." if n == 1 else '%d of your corrections made in "Fix translations" while the game was open were not '
                                 "in the game yet: writing them now." % n,
        remedy=write, safe=True, signal="corrections:%s" % fingerprint, key="corrections", action="reapply")]


def _redo_sentences(c, provisional, lost):
    from .project import Project
    project = Project(c.path, c.log)
    if lost:
        project.memory.update(lost)
        project._save_memory()
        project._update_machine(list(lost))
    src_lang, a = _unity_languages(c)
    texts = list(provisional)[:MAX_SENTENCES]
    failed, absent = 0, None
    if texts:
        name = c.translator or _profile_translator(c.profile)
        try:
            translator = create_backend(name, c.log)
        except BackendError as e:  # (e.g. local translator chosen but not installed) lost lines are saved
            # anyway; the others are left to the next "Analyze and translate", with the button to fix it
            absent, texts = e, []
        else:
            try:
                failed = project.translate_texts(texts, translator, src_lang, a)
            except Declined as e:  # the AI service costs money and the user said no: as without a translator
                absent, texts = e, []
    translations = {t: project.memory[t] for t in list(lost) + texts
                  if isinstance(project.memory.get(t), str) and project.memory[t]}
    entries = adapter_unity.xunity_cache_entries(c.folder, a)
    names = project.active_names(list(translations))
    substitute = {t: entries[t] for t in translations if t in entries and entries[t] == provisional.get(t)
                   and entries[t] != translations[t]
                   and not adapter_unity.check_xunity_cache({t: translations[t]}, src_lang, a, names)}
    counts = {}
    adapter_unity.write_xunity_cache(c.folder, a, translations, c.log, substitute=substitute, counts=counts,
                                      excluded=c.profile.get("missing_chars"))
    remaining_count = len(provisional) - len([t for t in texts if t in translations])
    text = "%d phrases translated and written to the game (%d temporary lines replaced)" % (
        len(translations), counts.get("replaced", 0))
    if remaining_count or failed:
        text += '; %d still untranslated ("Analyze and translate" retries them with new parameters)' % max(
            remaining_count, failed)
    if absent is not None:
        text += ". %s" % absent
        if getattr(absent, "code", None) == "TRANSLATOR_MISSING":
            return False, text, "install_local"
    return (not remaining_count), text


def _profile_translator(profile):
    from .backend import BACKEND, default
    name = profile.get("backend")
    if name in (None, "xunity-google"):
        name = "google"
    return name if name in BACKEND and name != "fake" else default()


def _verify_service_log(c):
    """The sessions of this game's live translator after the last write (servizio-xunity.log log, shared by all
    games): it counts if it did not start (port in use) or had no translators ready."""
    from . import ollama, xunity_service
    text = _read(os.path.join(ollama.folder(), "servizio-xunity.log"), 512 * 1024)
    if not text:
        return []
    # (porta: logs of earlier versions)
    ports = tuple(w % xunity_service.port_for(c.name) for w in ("Port %d ", "porta %d "))
    current_name, found = None, []
    for line in text.splitlines():
        m = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)$", line)
        if not m:
            continue
        message = m.group(2).strip()
        g = re.search(r"\((?:game|gioco): ([^)]+)\)\s*$", message)  # (gioco: logs of earlier versions)
        if g:
            current_name = g.group(1)
            continue
        # the "! ..." lines (port in use, a translator that does not start) and the translator queue left empty
        unlabeled = message.startswith(("Translators for new phrases: nobody",
                                        "Traduttori per le frasi nuove: nessuno"))
        if not message.startswith("!") and not unlabeled:
            continue
        is_ours = current_name == c.name or any(p in message for p in ports)
        if is_ours and (unlabeled or re.search(r"in use by another program|not ready|not available|not started"
                                        r"|occupata|non pronti|non disponibile|non avviato", message)):
            try:
                instant = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
            except (ValueError, OverflowError):
                continue
            if instant > c.reference:
                found.append((instant, message.lstrip("! ").strip()))
    if not found:
        return []
    return [Problem("SERVICE_LOG", "warning", "During the last session, the translator for new phrases had a "
                                                   'problem (%s: "%s").' % (_when(found[-1][0]), found[-1][1][:120]),
                     signal="service-log:%d" % int(found[-1][0]), action="create_report")]


def _remove_unity(c):
    from . import auto as automatic
    d = {}
    automatic.restore(c.folder, c.log, outcome=d)
    e = d.get("outcome")
    return (e is not None and e.code == "OK"), (e.reason if e is not None else "")


# --- games with translated files, Unreal, XNA ---------------------------------------------------------------

def _reapply(c, force_language=False):
    """Puts back the saved translations (like "Reapply", without network)."""
    from . import auto as automatic
    d = {}
    automatic.reapply(c.folder, c.log, outcome=d)
    e = d.get("outcome")
    if force_language:
        _put_back_added_language(c, force=True)
    if e is None:
        return False, "no result"
    success = e.code in ("OK", "PARTIAL") and (e.written or e.translated_items)
    text = "translations put back into the game (translated texts: %d%s)" % (
        e.translated_items, ", left untranslated: %d" % e.remaining if e.remaining else "") if success else \
        (e.reason or "failed")
    return success, text


def _verify_web_live(c):
    """Live translation (adapter_web_live): if the game put back its own preload.js (update, Steam file
    verification) the script is gone: it is put back (Reapply, without network)."""
    from . import adapter_web_live
    if adapter_web_live.installed(c.folder):
        return []
    preload = adapter_web_live.find_preload(c.folder)
    return [Problem("RESTORED_BY_GAME", "warning", "The game has reverted to its original file (preload.js): "
                                                        "perhaps due to an update or a Steam file verification. I'm "
                                                        "re-enabling the live translation.",
                     remedy=lambda: _reapply(c), safe=True,
                     signal="restored:%s" % (_mtime(preload) if preload else ""), key="reapply",
                     action="reapply")]


def _verify_file(c):
    """Games with translated files: the game (an update, Steam's "Verify integrity") put back its originals or
    changed them; the added language is gone."""
    problems, put_back, changed_files, removed = [], [], [], []
    rel_paths, catalogs, fingerprints = [], set(), {}
    for entry in c.profile.get("file") or []:
        if isinstance(entry, dict):
            # Unity Localization: also the catalog from which PatchSmith removed the CRC (if the game puts it back,
            # the translated bundle would no longer load)
            # (a packed web game: the archive of the file)
            rel_paths += [r for r in (archive.outer(entry.get("path")), entry.get("catalog"))
                          if r and r not in rel_paths]
            if entry.get("catalog"):
                catalogs.add(entry["catalog"])
    for rel in rel_paths:
        p = os.path.join(c.folder, *rel.split("/"))
        info = read_info(p)
        if not info or info.get("configurator"):
            continue
        for name in info.get("created", []):  # added language (e.g. local/italian.json) removed by the game
            if not os.path.exists(os.path.join(os.path.dirname(p), name)):
                removed.append(name)
        if not os.path.exists(p):
            continue
        try:
            current = fingerprints[rel] = _hash_file(p)
        except OSError:
            continue
        if info.get("created_only"):
            if current != info["original_hash"]:
                changed_files.append(rel)
        elif current == info["original_hash"]:
            put_back.append((rel, current))
        elif current not in info.get("written_hashes", []) and not _has_tag(p):
            changed_files.append(rel)
    if put_back or removed:
        names = [r for r, _ in put_back] + removed
        problems.append(Problem(
            "RESTORED_BY_GAME", "warning", "The game has restored its original files (%s): perhaps due to an "
                                                "update or a Steam file verification. I am restoring the saved "
                                                "translations." % ", ".join(names[:3]),
            remedy=lambda: _reapply(c, force_language=bool(removed)), safe=True,
            signal="restored:" + "|".join(sorted("%s=%s" % x for x in put_back) + sorted(removed)),
            key="reapply", action="reapply"))
    new_catalogs = [r for r in changed_files if r in catalogs]
    if new_catalogs and len(new_catalogs) == len(changed_files):
        # an update changed only the bundle catalog (not the text tables): the new one has the CRC of the original
        # table again and the game would not load the translated one (missing texts). Reapply removes the CRC
        # from the new catalog (which becomes the original, with its backup).
        problems.append(Problem(
            "RESTORED_BY_GAME", "warning", "A game update changed its file list (%s) and brought back the check "
                                                "that prevents loading translated texts. I'm removing it again and "
                                                "putting back the saved translations." % ", ".join(new_catalogs),
            remedy=lambda: _reapply(c), safe=True,
            signal="catalog:" + "|".join(sorted("%s=%s" % (r, fingerprints[r]) for r in new_catalogs)),
            key="reapply", action="reapply"))
        changed_files = []
    if changed_files:
        problems.append(Problem(
            "UPDATED", "warning", "After the translation the game changed %d text files (e.g. %s): maybe an update. "
                                    'Press "Analyze and translate" to translate the new texts too (the ones already '
                                    "translated stay)." % (len(changed_files), changed_files[0]),
            signal="changed:" + "|".join(sorted(changed_files)), action="translate"))
    if c.engine == "gamemaker" and not removed:
        problems += _verify_added_language(c)
    return problems


def _added_language(c):
    """(name of the added language written by PatchSmith in the options, game languages) or (None, None)."""
    from . import auto as automatic, official_language
    entries = [v for v in c.profile.get("file") or [] if isinstance(v, dict) and v.get("new_language")]
    log_file = official_language._read_log(c.folder) or {}
    if not entries or log_file.get("kind") != "gamemaker_options" or not log_file.get("written"):
        return None, None
    languages = automatic.folder_languages(c.folder, entries[0]["path"]) | {log_file["written"]}
    return log_file["written"], languages


def _verify_added_language(c):
    """GameMaker with the translation as an added language: another language is chosen in the game's options. It is
    unknown whether the player chose it: it says how to set it back, without touching anything."""
    from . import language_gamemaker
    written_lang, languages = _added_language(c)
    if not written_lang:
        return []
    try:
        path, spot = language_gamemaker.search(c.folder, languages)
    except OSError:
        return []
    if path is None or spot[3] == written_lang:
        return []
    return [Problem("LANGUAGE_ADDED", "info", "In the game, the language '%s' has been selected: the translation is "
                                               "in language '%s'. If you wish, you can select it in the game under "
                                               "Options > Language." % (spot[3], written_lang),
                     signal="language:%s:%s" % (spot[3], int(_mtime(path) or 0)))]


def _put_back_added_language(c, force=False):
    from . import official_language
    written_lang, languages = _added_language(c)
    if written_lang:
        official_language.set_added_language(c.folder, written_lang, languages, c.log, force=force)


def _verify_unreal(c):
    problems = []
    manifest = adapter_unreal.read_manifest(c.folder)
    if not manifest:
        return []
    dropped = [rel for rel in manifest["file"] if not os.path.exists(os.path.join(c.folder, *rel.split("/")))]
    if dropped:
        problems.append(Problem(
            "TRANSLATION_REMOVED", "warning", "The file with the translation (%s) is no longer in the game: "
                                          "perhaps due to an update. I'll re-add it with the saved translations."
                                          % os.path.basename(dropped[0]),
            remedy=lambda: _reapply(c), safe=True, signal="removed:" + "|".join(sorted(dropped)), key="reapply",
            action="reapply"))
    for log_file in _unreal_logs(c.folder, manifest):
        t = _mtime(log_file)
        if not t or t <= c.reference:
            continue
        text = _read(log_file)
        if not dropped and not re.search(r"Mounting pak file .*%s" % re.escape(adapter_unreal.PAK_PREFIX), text):
            problems.append(Problem(
                "PAK_NOT_LOADED", "warning", "The last time you played, the game didn't load the translation file: "
                                              "maybe it uses signed archives or a newer format. Create a report to "
                                              "send to whoever is helping you with PatchSmith.",
                signal="pak:%d" % int(t), action="create_report"))
        # (the culture of the translated texts: with the language chosen as "Automatic" the profile does not say it, and
        # up to version 0.4.0 it is only in the names of the files: <target>/en/<target>.locres; the first one is that
        # of most texts)
        cultures = manifest.get("cultures") or sorted(
            n.split("/")[-2] for n in manifest.get("sources") or () if "/" in n)
        origin = (cultures or [c.profile.get("source_language") or "en"])[0].split("-")[0]
        languages = set(re.findall(r"Overriding language with [^(]*\(([^)]+)\)", text))
        other_ones = sorted(x for x in languages if x.split("-")[0].lower() not in (origin, language.AUTO))
        if other_ones:
            problems.append(Problem(
                "UNREAL_LANGUAGE", "info", "The last time you played, the game used the '%s' language: the translation "
                                         "takes the place of the original one (%s). Choose %s in the game options." % (
                    other_ones[0], language.label(origin), language.label(origin)),
                signal="language:%s:%d" % (other_ones[0], int(t))))
    try:
        current_count = adapter_unreal.current_sources(c.folder, manifest)
    except Exception:  # noqa: BLE001 - unreadable archives: "Analyze and translate" reports it
        current_count = None
    if current_count and manifest.get("sources") and current_count != manifest.get("sources"):
        problems.append(Problem(
            "UPDATED", "warning", 'The game has been updated: press "Analyze and translate" to translate the new '
                                    "texts too (the ones already translated are kept).", signal="sources:" + _sha1(
                json.dumps(sorted(current_count.items())).encode("utf-8")), action="translate"))
    return problems


def _unreal_logs(folder, manifest):
    """The Unreal game logs (%LOCALAPPDATA%\\<Project>\\Saved\\Logs\\<Project>.log) of the projects with a
    PatchSmith pak (<Project>/Content/Paks/<pak>), even if the chosen folder is the project's."""
    if not os.environ.get("LOCALAPPDATA"):
        return []
    projects = set()
    for rel in manifest.get("file") or {}:
        parts = os.path.normpath(os.path.join(folder, *rel.split("/"))).split(os.sep)
        if len(parts) >= 4:
            projects.add(parts[-4])
    return [os.path.join(os.environ["LOCALAPPDATA"], p, "Saved", "Logs", p + ".log") for p in sorted(projects)]


def _sha1(data):
    import hashlib
    return hashlib.sha1(data).hexdigest()


def _verify_xna(c):
    problems = []
    manifest = adapter_xna.read_manifest(c.folder)
    if not manifest:
        return []
    dropped = [rel for rel in manifest["file"] if not os.path.exists(os.path.join(c.folder, *rel.split("/")))]
    if dropped:
        problems.append(Problem(
            "TRANSLATION_REMOVED", "warning", "The files with the translations (%s) are no longer in the game: "
                                          "perhaps due to an update. I'll re-add them with the saved translations."
                                          % ", ".join(dropped[:2]),
            remedy=lambda: _reapply(c), safe=True, signal="removed:" + "|".join(sorted(dropped)), key="reapply",
            action="reapply"))
    changed_files = []
    for name, fingerprint in (manifest.get("sources") or {}).items():
        p = os.path.join(c.folder, name)
        try:
            if adapter_xna._sha256(p) != fingerprint:
                changed_files.append(name)
        except OSError:
            changed_files.append(name)
    if changed_files:
        problems.append(Problem(
            "UPDATED", "warning", 'The game has been updated (%s): press "Analyze and translate" to translate the '
                                    "new texts too." % ", ".join(changed_files[:2]),
            signal="sources:" + "|".join(sorted(changed_files)), action="translate"))
    return problems


RENPY_ERRORS = ("traceback.txt", "errors.txt")  # written by Ren'Py next to the executable when it shows its error page


def _godot_folder(c):
    """The folder of the game's package, where the translation is."""
    entry = c.profile.get("godot") or {}
    return os.path.dirname(os.path.join(c.folder, *str(entry.get("pck") or "x").split("/")))


def _verify_godot(c):
    folder, entry = _godot_folder(c), c.profile.get("godot") or {}
    problems = []
    dropped = adapter_godot.missing_files(folder)
    if dropped:
        problems.append(Problem(
            "TRANSLATION_REMOVED", "warning", "The files with the translations (%s) are no longer in the game: "
                                          "perhaps due to an update. I'll re-add them with the saved translations."
                                          % ", ".join(dropped[:2]),
            remedy=lambda: _reapply(c), safe=True, signal="removed:" + "|".join(sorted(dropped)), key="reapply",
            action="reapply"))
    changed = adapter_godot.package_changed(folder)
    if changed:
        problems.append(Problem(
            "UPDATED", "warning", 'The game has been updated (%s): press "Analyze and translate" to translate the '
                                    "new texts too." % changed,
            signal="package:%s" % changed, action="translate"))
    return problems + _new_texts(c, godot_texts.new_seen(folder, entry) if entry.get("texts") else [])


def _new_texts(c, new):
    """The problem for the texts seen while playing that are not translated yet (Godot, Ren'Py), if there are any."""
    if not new:
        return []
    n, example = len(new), " ".join(new[0].split())[:60]
    signal = "seen:" + _sha1("|".join(new).encode("utf-8"))[:12]
    if c.retranslate:
        return [Problem(
            "SENTENCES_TO_REDO", "info", 'While you were playing, %d new texts appeared (e.g. "%s"): translating '
                                         "them now." % (n, example),
            remedy=lambda: _add_seen(c), safe=True, signal=signal, action="translate")]
    # (not while PatchSmith is opening: see _verify_journal)
    return [Problem(
        "SENTENCES_TO_RETRANSLATE", "warning", 'While you were playing, %d new texts appeared (e.g. "%s"): '
                                               'press "Re-translate" to translate them now (the next "Analyze '
                                               'and translate" also does it).' % (n, example),
        action="retranslate", signal=signal, extra={"sentences": n})]


def _add_seen(c):
    """Translates the texts seen while playing and adds them to the translation in the game."""
    from . import auto as automatic
    d = {}
    complete = automatic.renpy_full if c.engine == "renpy" else automatic.godot_complete
    done = complete(c.path, c.log, network=True, backend=c.translator or _profile_translator(c.profile), outcome=d)
    e = d.get("outcome")
    text = "translations in the game: %d%s" % (e.translated_items, ", left untranslated: %d" % e.remaining
                                               if e.remaining else "") if e is not None else ""
    # (not done for the whole game, where something can't be read or translated: the new texts are there)
    return bool(done or e is not None and e.written and not e.remaining), text


def _verify_added(c, module):
    """The files added by an adapter that lists them, with the game's files that it read, in its manifest (Ren'Py,
    gettext): some are gone, or the game was updated."""
    problems = []
    manifest = module.read_manifest(c.folder)
    if not manifest:
        return []
    dropped = module.missing_files(c.folder, manifest)
    if dropped:
        problems.append(Problem(
            "TRANSLATION_REMOVED", "warning", "The files with the translations (%s) are no longer in the game: "
                                          "perhaps due to an update. I'll re-add them with the saved translations."
                                          % ", ".join(dropped[:2]),
            remedy=lambda: _reapply(c), safe=True, signal="removed:" + "|".join(sorted(dropped)), key="reapply",
            action="reapply"))
    changed_files = module.changed_sources(c.folder, manifest)
    if changed_files:
        problems.append(Problem(
            "UPDATED", "warning", 'The game has been updated (%s): press "Analyze and translate" to translate the '
                                    "new texts too." % ", ".join(changed_files[:2]),
            signal="sources:" + "|".join(changed_files), action="translate"))
    return problems


def _verify_renpy(c):
    problems = _verify_added(c, adapter_renpy)
    for name in RENPY_ERRORS:
        path = os.path.join(c.folder, name)
        t = _mtime(path)
        if not t or t <= c.reference:
            continue
        # the error may be the game's own: only one that names PatchSmith's files is surely due to the translation
        ours = bool(re.search(r"patchsmith_(?:start|texts_\d+)\.rpy", _read(path)))
        problems.append(Problem(
            "GAME_ERROR", "error",
            ("The last time you played, the game stopped with an error in the translation files (%s): press \"Restore "
             "originals\" to go back to the original game (the translations stay saved)." % name) if ours else
            ("The last time you played, the game showed an error (%s). If it happens again, press \"Restore "
             "originals\" to see whether it depends on the translation (the translations stay saved)." % name),
            remedy=lambda: _remove_file(c), safe=False, signal="%s:%d" % (name, int(t)), key="restore",
            action="restore"))
    return problems + _new_texts(c, _seen_renpy(c))


def _seen_renpy(c):
    """The texts to translate among those that the script in the game noted, without those already asked for other
    values of theirs."""
    entry = c.profile.get("renpy") or {}
    new = adapter_renpy.new_seen(c.folder, entry)
    if not new or not adapter_renpy.manifest_present(c.folder):
        return []
    try:
        found = adapter_renpy.read_texts(adapter_renpy.Game(c.folder), c.profile["target_language"])
    except (adapter_renpy.RenpyError, OSError):  # (e.g. the game was uninstalled: only the added files are left)
        return []
    before = adapter_renpy.with_seen(found, entry.get("seen") or []).entries
    return [t for t in adapter_renpy.with_seen(found, new).entries if t not in before]


# --- crashes of the other engines (Windows Application log) -------------------------------------------------

def crash_events(since):
    """Program crashes from the Windows Application log after the time 'since' (at most EVENT_DAYS days ago), read
    only: [{id, instant, code (1000 or 1026), app, path, text}]. 1000: a program crash (with the executable's
    path); 1026: unhandled .NET error (only the executable's name, in the text). Empty if it cannot be read."""
    if not sys.platform.startswith("win"):
        return []
    seconds = max(60.0, min(time.time() - (since or 0), EVENT_DAYS * 86400.0))
    question = "*[System[(EventID=1000 or EventID=1026) and TimeCreated[timediff(@SystemTime) <= %d]]]" % int(
        seconds * 1000)
    try:
        r = subprocess.run(["wevtutil", "qe", "Application", "/q:" + question, "/f:xml", "/rd:true", "/c:500"],
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0:
        return []
    return read_events(r.stdout)


def read_events(data):
    """The events from wevtutil's XML (bytes: UTF-8 or the Windows encoding)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("mbcs" if sys.platform.startswith("win") else "latin-1", "replace")
    try:
        root = ET.fromstring("<Eventi>%s</Eventi>" % text)
    except ET.ParseError:
        return []
    ns = "{http://schemas.microsoft.com/win/2004/08/events/event}"
    events = []
    for ev in root.iter(ns + "Event"):
        try:
            code = int(ev.findtext("%sSystem/%sEventID" % (ns, ns)) or 0)
            created = ev.find("%sSystem/%sTimeCreated" % (ns, ns)).get("SystemTime")
            instant = datetime.datetime.strptime(created[:19], "%Y-%m-%dT%H:%M:%S").replace(
                tzinfo=datetime.timezone.utc).timestamp()
        except (AttributeError, TypeError, ValueError):
            continue
        ev_data = {d.get("Name") or str(i): d.text or "" for i, d in enumerate(ev.iter(ns + "Data"))}
        event_text = "\n".join(ev_data.values())
        app, path = ev_data.get("AppName"), ev_data.get("AppPath")
        if code == 1026:
            m = re.search(r"^[^:\n]*:\s*(\S+\.exe)\s*$", event_text, re.M | re.I)
            app = m.group(1) if m else None
        events.append({"id": ev.findtext("%sSystem/%sEventRecordID" % (ns, ns)) or "%d-%d" % (code, instant),
                       "instant": instant, "code": code, "app": app, "path": path, "text": event_text})
    return events


def _executables(folder):
    """The (lowercase) names of the game's executables: in the folder and in subfolders up to two levels deep."""
    names = set()
    for root, dirs, files in os.walk(folder):
        if os.path.relpath(root, folder).count(os.sep) >= 2:
            dirs[:] = []
        names |= {f.lower() for f in files if f.lower().endswith(".exe")}
    return names


def game_crash(folder, events, since):
    """The crash events of the game's executable (inside its folder) after 'since'."""
    output, exe = [], None
    for ev in events:
        if ev["instant"] <= since:
            continue
        if ev.get("path"):
            if _inside(ev["path"], folder):
                output.append(ev)
        elif ev.get("app"):
            if exe is None:
                exe = _executables(folder)
            if ev["app"].lower() in exe:
                output.append(ev)
    return output


def _verify_crash_events(c, events):
    crash = game_crash(c.folder, events if events is not None else crash_events(c.reference), c.reference)
    if not crash:
        return []
    most_recent = max(crash, key=lambda e: e["instant"])
    repeats = "%d times, last on %s" % (len(crash), _when(most_recent["instant"])) if len(crash) > 1 else \
        "on %s" % _when(most_recent["instant"])
    return [Problem("CRASH", "error", "The game closed suddenly after the translation (%s). If it happens every time, "
                                       'press "Restore originals" to go back to the original files (the translations '
                                       "stay saved) and create a report." % repeats,
                     remedy=lambda: _remove_file(c), safe=False,
                     signal="events:" + ",".join(sorted(str(e["id"]) for e in crash)), action="restore")]


def _remove_file(c):
    from . import auto as automatic
    d = {}
    automatic.restore(c.folder, c.log, outcome=d)
    e = d.get("outcome")
    return (e is not None and e.code == "OK"), (e.reason if e is not None else "")


# --- installation and reference point ---------------------------------------------------------------------

def _installed(c):
    """True if the game has PatchSmith's translation for this game profile."""
    if not c.folder or not os.path.isdir(c.folder):
        return False
    if c.engine == "unity":
        return adapter_unity.manifest_present(c.folder)
    if c.engine == "unreal":
        return adapter_unreal.manifest_present(c.folder)
    if c.engine == "xna":
        return adapter_xna.manifest_present(c.folder)
    if c.engine == "renpy":
        return adapter_renpy.manifest_present(c.folder)
    if c.engine == "gettext":
        return adapter_gettext.manifest_present(c.folder)
    if c.engine == "godot":
        return adapter_godot.manifest_present(_godot_folder(c))
    if c.engine == "web-live":  # the script in preload.js (or its backup, if the game put the original back)
        from . import adapter_web_live
        preload = adapter_web_live.find_preload(c.folder)
        return bool(preload and read_info(preload))
    return any(_entry_info(c, v) for v in c.profile.get("file") or [])


def is_installed(profile_path):
    """True if PatchSmith's translation is in the game of this game profile. Read only."""
    return _installed(_Context(profile_path, _read_profile(profile_path), {}, None, False, None))


def never_started(profile_path):
    """True if a Unity game was never started from its folder with the translation (as far as its logs tell; for the
    other engines it is not known: False). Read only."""
    c = _Context(profile_path, _read_profile(profile_path), read_state(profile_path), None, False, None)
    c.reference = reference(c)
    return c.engine == "unity" and not c.state.get("started") and not _started(c)


def _started(c):
    """True if the logs say that a Unity game was started from its folder: BepInEx's one is only there with the
    translation, Unity's counts if it came after PatchSmith's last write."""
    return os.path.isfile(os.path.join(c.folder, *adapter_unity.BEPINEX_LOG.split("/"))) or bool(_player_logs(c))


def crash_seen_by_windows(profile_path):
    """What the check says of a crash that is only in the Windows log (message, or None), for the engines whose check
    looks for it elsewhere. Read only."""
    c = _Context(profile_path, _read_profile(profile_path), read_state(profile_path), None, False, None)
    if c.engine not in ("unity", "web-live"):
        return None
    c.reference = reference(c)
    try:
        problems = _verify_crash_events(c, None)
    except Exception:  # noqa: BLE001 - the Windows log is just an extra clue
        return None
    return problems[0].message if problems else None


def forget_fix(profile_path, key):
    """A fix made by the check that the player has undone: if the problem comes back it is fixed again."""
    state = read_state(profile_path)
    if (state.get("remedies") or {}).pop(key, None):
        _save_state(profile_path, state)


def fixed_last_time(profile_path, codes):
    """The outcome of the last check, if it fixed a problem with one of these codes and the game has not been started
    since (known only for Unity, from the logs), otherwise None. Read only."""
    profile, state = _read_profile(profile_path), read_state(profile_path)
    if profile.get("engine") != "unity" or signals(profile_path, profile) != (state.get("seen") or {}):
        return None
    if not any(isinstance(p, dict) and p.get("code") in codes and p.get("state") == "fixed"
               for p in last(profile_path).get("problems") or ()):
        return None
    return saved_outcome(profile_path)


def choose_added_language(profile_path, log=print):
    """GameMaker: the added language with the translation is chosen again in the game's options, also if the player had
    chosen another one. True if it is the chosen one now."""
    c = _Context(profile_path, _read_profile(profile_path), {}, log, True, None)
    _put_back_added_language(c, force=True)
    return not _verify_added_language(c)


def _entry_info(c, entry):
    rel = entry.get("path") if isinstance(entry, dict) else None
    if not rel:
        return None
    info = read_info(os.path.join(c.folder, *archive.outer(rel).split("/")))
    return info if info and not info.get("configurator") else None


def reference(c):
    """The time of PatchSmith's last write to the game: manifest, command and plugin of the live translator,
    information of the translated files, fixes made by this check. Older signals do not count (they were already
    there when PatchSmith last wrote)."""
    timestamps = [c.last_remedy()]
    if c.engine == "unity":
        for rel in (adapter_unity.MANIFEST, adapter_unity.SERVICE_CONFIG, adapter_unity.SERVICE_PLUGIN):
            timestamps.append(_mtime(os.path.join(c.folder, *rel.split("/"))) or 0)
    elif c.engine == "unreal":
        timestamps.append(_mtime(os.path.join(c.folder, adapter_unreal.MANIFEST)) or 0)
    elif c.engine == "xna":
        timestamps.append(_mtime(os.path.join(c.folder, adapter_xna.MANIFEST)) or 0)
    elif c.engine == "renpy":
        timestamps.append(_mtime(os.path.join(c.folder, adapter_renpy.MANIFEST)) or 0)
    elif c.engine == "gettext":
        timestamps.append(_mtime(os.path.join(c.folder, adapter_gettext.MANIFEST)) or 0)
    elif c.engine == "godot":
        timestamps.append(_mtime(os.path.join(_godot_folder(c), adapter_godot.MANIFEST)) or 0)
    paths = {archive.outer(e["path"]) for e in c.profile.get("file") or [] if isinstance(e, dict) and e.get("path")}
    for rel in paths:
        for suffix in INFO_SUFFIXES:  # (also the name used by versions up to 0.12)
            timestamps.append(_mtime(os.path.join(c.folder, *rel.split("/")) + suffix) or 0)
    return max(timestamps)


def signals(profile_path, profile=None):
    """{signal: value} of a game, quick to read (file dates): they change when playing, when the game updates and
    when PatchSmith writes. Empty if the translation is not installed. A completed check saves them in 'seen': when
    PatchSmith opens, only the games with different signals are checked (to_check)."""
    profile = profile if profile is not None else _read_profile(profile_path)
    c = _Context(profile_path, profile, {}, None, False, None)
    if not _installed(c):
        return {}
    output = {}

    def date(key, path):
        """Date (to the millisecond) and size: a file put back right after a write still changes."""
        try:
            st = os.stat(path)
        except (OSError, TypeError, ValueError):
            return
        output[key] = "%d/%d" % (st.st_mtime_ns // 1_000_000, st.st_size)

    if c.engine == "unity":
        for rel in (adapter_unity.MANIFEST, adapter_unity.BEPINEX_LOG, adapter_unity.SERVICE_STATE,
                    adapter_unity.SERVICE_CONFIG):
            date(rel, os.path.join(c.folder, *rel.split("/")))
        manifest = adapter_unity.read_manifest(c.folder) or {}
        output["version"] = manifest.get("patchsmith_version") or "-"
        # PatchSmith updated: the games installed with the previous version are checked again (VERSION)
        output["patchsmith"] = __version__
        try:
            logs = unity_logs(c.folder)
        except OSError:
            logs = {}
        for p in logs.get("player", []):
            date("unity:" + os.path.basename(p), p)
        for name, instant, _ in unity_crash(logs):
            output["crash:" + name] = int(instant)
        from .xunity_service import journal_path
        date("journal", journal_path(c.name))
        if profile.get("name") and profile.get("target_language"):  # pending fixes (PENDING_FIXES)
            from .corrections import to_write_path
            date("to_write", to_write_path(profile))
    elif c.engine == "renpy":
        date("manifest", os.path.join(c.folder, adapter_renpy.MANIFEST))
        manifest = adapter_renpy.read_manifest(c.folder) or {}
        for rel in manifest.get("file") or {}:
            date(rel, os.path.join(c.folder, *rel.split("/")))
        output["sources"] = _sha1("|".join(adapter_renpy.changed_sources(c.folder, manifest)).encode("utf-8"))
        for name in RENPY_ERRORS + (adapter_renpy.SEEN,):
            date(name, os.path.join(c.folder, name))
    elif c.engine == "godot":
        folder = _godot_folder(c)
        manifest = adapter_godot.read_manifest(folder) or {}
        names = [adapter_godot.MANIFEST, adapter_godot.SEEN] + list(manifest.get("file") or {})
        for name in names + [(manifest.get("package") or {}).get("name")]:
            if name:
                date(name, os.path.join(folder, name))
    elif c.engine in ("unreal", "xna", "gettext"):
        module = {"unreal": adapter_unreal, "xna": adapter_xna}.get(c.engine, adapter_gettext)
        date("manifest", os.path.join(c.folder, module.MANIFEST))
        manifest = module.read_manifest(c.folder) or {}
        for rel in list(manifest.get("file") or {}) + list(manifest.get("sources") or {}):
            date(rel, os.path.join(c.folder, *rel.split("/")))
        if c.engine == "unreal":
            for log_file in _unreal_logs(c.folder, manifest):
                date("log:" + os.path.splitext(os.path.basename(log_file))[0], log_file)
    else:
        for entry in profile.get("file") or []:
            rel = archive.outer(entry.get("path")) if isinstance(entry, dict) else None
            info = _entry_info(c, entry) if rel not in output else None
            if not info:
                continue
            p = os.path.join(c.folder, *rel.split("/"))
            date(rel, p)
            for name in info.get("created", []):
                date("created:" + name, os.path.join(os.path.dirname(p), name))
        if c.engine == "unity-localization":  # the Unity log: the letters the fonts lack (MISSING_FONT_CHARS)
            try:
                for p in unity_logs(c.folder).get("player", []):
                    date("unity:" + os.path.basename(p), p)
            except OSError:
                pass
        if c.engine == "gamemaker" and os.environ.get("LOCALAPPDATA"):
            for exe in sorted(_executables(c.folder))[:5]:
                options = os.path.join(os.environ["LOCALAPPDATA"], os.path.splitext(exe)[0])
                for p in glob.glob(os.path.join(glob.escape(options), "*"))[:20]:
                    if os.path.isfile(p):
                        date("options:" + os.path.basename(p), p)
    return output


STATE_ORDER = ("removed", "updated", "translated")
_STATES = {"RESTORED_BY_GAME": "removed", "TRANSLATION_REMOVED": "removed", "MISSING_FILES": "removed",
           "UPDATED": "updated"}


def translation_state(profile_path, profile):
    """'translated', 'updated' (after the translation the game got new files), 'removed' (the game put its own files
    back, or was installed again) or None (not translated, or "Restore originals" was pressed). Read only, and quick:
    the rest of the check only if something changed since the last one."""
    folder, state = profile.get("game_folder"), read_state(profile_path)
    if not folder or not os.path.isdir(folder) or profile.get("backend") == "fake" or _uninstalled(folder, profile):
        return None
    now = signals(profile_path, profile)
    if not now:
        # "Restore originals" empties 'seen' (from 0.5.2 on: for older ones it is not known who removed it)
        return "removed" if state.get("seen") and _version_tuple(state.get("version")) >= (0, 5, 2) else None
    if now == state.get("seen"):
        codes = [p.get("code") for p in (state.get("last") or {}).get("problems") or ()
                 if isinstance(p, dict) and p.get("state") in TO_DO]
    else:
        codes = [p.code for p in check(profile_path, False, lambda _m: None, events=[], retranslate=False)]
    found = {_STATES[code] for code in codes if code in _STATES}
    return next((s for s in STATE_ORDER if s in found), "translated")


def _uninstalled(folder, profile):
    """True if the game's programs are gone: the store removed its files and left those it does not know (ours)."""
    from . import auto as automatic
    before = (profile.get("identity") or {}).get("exe")
    return bool(before) and not set(before) & set(automatic.identity(folder, steam=False).get("exe") or ())


def translated_games():
    """[(game folder, translation_state, language)] of the games translated on this PC."""
    from . import auto as automatic
    output = []
    for path, profile in automatic.list_profiles():
        try:
            state = translation_state(path, profile)
        except Exception:  # noqa: BLE001 - an unreadable game does not stop the others
            continue
        if state:
            output.append((os.path.abspath(profile["game_folder"]), state, profile.get("target_language")))
    return output


def forget_seen(profile_path):
    """After "Restore originals": the translation is no longer in the game because the player removed it."""
    state = read_state(profile_path)
    if state.get("seen"):
        state.update(seen={}, version=__version__)
        _save_state(profile_path, state)


def to_check(events=None):
    """The game profiles of games with new signals since the last check (or never checked), with the translation
    installed: [game profile path]. Fast: only file dates (and one read of the Windows crash log for non-Unity
    games)."""
    from . import auto as automatic
    selected, others = [], []
    for path, profile in automatic.list_profiles():
        folder = profile.get("game_folder")
        if not folder or not os.path.isdir(folder) or profile.get("backend") == "fake":
            continue
        try:
            current_count = signals(path, profile)
        except Exception:  # noqa: BLE001 - an unreadable game does not stop the others
            continue
        if not current_count:
            continue
        if current_count != (read_state(path).get("seen") or {}):
            selected.append(path)
        elif profile.get("engine") != "unity":
            others.append((path, profile))
    if others:  # new Windows crashes for the games that have no other signals
        if events is None:
            events = crash_events(min(read_state(p).get("events_since") or 0 for p, _ in others))
        for path, profile in others:
            state = read_state(path)
            already = set(state.get("events") or [])
            # only those after its last check: it has already seen the earlier ones (or they came before
            # PatchSmith's last write), otherwise it would be checked again at every startup
            new_items = [e for e in game_crash(os.path.abspath(profile["game_folder"]), events,
                                                state.get("events_since") or 0) if str(e["id"]) not in already]
            if new_items:
                selected.append(path)
    return selected


# --- the check -------------------------------------------------------------------------------------------

def check(profile_path, apply=True, log=print, translator=None, events=None, retranslate=True):
    """Checks a game after playing. apply=True: the safe fixes start (with the game closed, once per signal) and
    the result is saved in profiles/<name>.controllo.json; False: read only, writes nothing.
    translator: to re-translate the lines left provisional while playing (default: the game profile's one).
    retranslate=False (the check when the interface opens): those lines are not re-translated now, they stay to do
    (SENTENCES_TO_RETRANSLATE, action 'retranslate'); the quick checks and their fixes are made anyway.
    events: the Windows crashes already read (for the tests; default: crash_events). Returns [Problem]."""
    log = log or (lambda _m: None)
    profile = _read_profile(profile_path)
    state = read_state(profile_path)
    c = _Context(profile_path, profile, state, log, apply, translator, retranslate, events)
    log("Check after playing: %s" % c.title_text)
    if not _installed(c):
        log("  Translation not installed in %s: nothing to check." % (c.folder or "?"))
        if apply and state:  # (e.g. removed with "Restore originals"): earlier problems no longer apply
            state.update(seen={}, last_check=_now(), last={"when": _now(), "fixed_count": 0,
                                                                      "to_do": 0, "problems": []})
            try:
                _save_state(profile_path, state)
            except OSError:
                pass
        return []
    c.reference = reference(c)
    log("  Only what happened after PatchSmith last wrote to the game (%s) counts."
        % _when(c.reference))
    if c.engine == "unity":
        if _started(c):
            state["started"] = True  # (it stays when PatchSmith writes in the game again)
        problems = _verify_unity(c)
    elif c.engine == "web-live":
        problems = _verify_web_live(c)
    else:
        problems = _verify_file(c) if c.engine not in ("unreal", "xna", "renpy", "godot", "gettext") else []
        if c.engine == "unity-localization":  # (Unity's Player.log: without BepInEx it is the only log)
            problems += _verify_font(c, _player_logs(c))
        if c.engine == "unreal":
            problems += _verify_unreal(c)
        elif c.engine == "xna":
            problems += _verify_xna(c)
        elif c.engine == "renpy":
            problems += _verify_renpy(c)
        elif c.engine == "gettext":
            problems += _verify_added(c, adapter_gettext)
        elif c.engine == "godot":
            problems += _verify_godot(c)
        crash = _verify_crash_events(c, events)
        problems += crash
    problems += _verify_temp_files(c)
    for p in problems:  # the technical details only in the log
        if p.detail:
            log("  (%s: %s)" % (p.code, p.detail))
    _run_remedies(c, problems)
    if any(p.state == "postponed" for p in problems):
        # game open: nothing is written, not even the result (the next check starts over)
        apply = False
    if apply:
        state["seen"] = signals(profile_path, profile)
        if c.engine != "unity":  # the Windows crashes already seen (they are not files: they are not in 'seen')
            seen = {i for p in problems if p.signal.startswith("events:") for i in p.signal[len("events:"):].split(",")}
            state["events"] = sorted(set(state.get("events") or []) | seen)[-200:]
            state["events_since"] = time.time()
        # the journal lines already seen (redone, or tried once) are not picked up again: "Analyze and translate"
        # retries the remaining ones (provisional cache lines, see automatic._cache_lines_to_redo)
        for p in problems:
            if p.code == "SENTENCES_TO_REDO" and p.state in ("fixed", "failed", "already_tried"):
                c.journal_until = max(c.journal_until or "", p.extra.get("journal_until") or "")
        if c.journal_until:
            state["journal_until"] = c.journal_until
    if apply:
        state["last_check"] = _now()
        state["version"] = __version__
        state["last"] = {"when": _now(), "fixed_count": sum(p.state == "fixed" for p in problems),
                           "to_do": sum(p.state in TO_DO for p in problems),
                           "problems": [p.as_dict() for p in problems]}
        try:
            _save_state(profile_path, state)
        except OSError as e:
            log("  ! I wasn't able to save the result of the check (%s)" % e)
    for line in lines(problems):
        log("  " + line)
    return problems


TO_DO = ("to_do", "failed", "already_tried")


def _verify_temp_files(c):
    """Temporary files left in the translation memory by an interrupted save (e.g. the game closed suddenly while
    the live translator was saving): those of this game's translation memory and of the shared memory."""
    folder = os.path.dirname(memory_path(c.profile))
    now = time.time()
    old_files = [p for p in glob.glob(os.path.join(glob.escape(folder), "*.tmp"))
              if os.path.basename(p).startswith((c.name + ".", "comune.")) and os.path.isfile(p)
              and now - (_mtime(p) or now) > shared_file.OLD_TEMP_AGE]
    if not old_files:
        return []
    def remove():
        dropped = 0
        for p in old_files:
            try:
                if time.time() - os.path.getmtime(p) > shared_file.OLD_TEMP_AGE:
                    os.remove(p)
                    dropped += 1
            except OSError:
                pass
        return "%d removed" % dropped

    return [Problem("TEMP_FILES", "info",
                    "In the translation memory a temporary file remains from an interrupted save: removing it (the "
                    "translations are safe in the real files)." if len(old_files) == 1 else
                    "In the translation memory there are %d temporary files remaining from an interrupted save: "
                    "removing them (the translations are safe in the real files)." % len(old_files),
                     remedy=remove, safe=True, signal="tmp:" + "|".join(sorted(os.path.basename(p)
                                                                                     for p in old_files)))]


def _already_tried(state, key, signal):
    return next((v for v in (state.get("remedies") or {}).get(key) or [] if isinstance(v, dict)
                 and v.get("signal") == signal), None)


def _record(state, key, signal, success, detail):
    entries = [v for v in (state.setdefault("remedies", {}).get(key) or []) if isinstance(v, dict)]
    entries.append({"signal": signal, "when": _now(), "ts": time.time(), "success": bool(success),
                 "detail": str(detail)[:300]})
    state["remedies"][key] = entries[-MAX_SAVED_ATTEMPTS:]


def _run_remedies(c, problems):
    """The safe fixes, with the game closed, once per signal (apply=True); the others stay to do."""
    candidates = [p for p in problems if p.remedy is not None and p.safe]
    if c.apply and candidates and c.is_open():
        c.log("  The game is open: I'll make the fixes at the next check, with the game closed.")
    handled, actions = {}, {}
    for p in problems:
        if p.remedy is None or not p.safe:
            p.state = "to_do" if p.action else "info"
            continue
        key = p.key or p.code
        attempted = _already_tried(c.state, key, p.signal)
        if attempted:
            p.state = "already_tried"
            p.detail = "already tried to fix it on %s (%s), but the problem is still there" % (
                _when(attempted.get("ts")), attempted.get("detail") or "")
            continue
        if not c.apply:
            p.state = "to_fix"
            continue
        if c.is_open():
            p.state = "postponed"
            continue
        if key not in handled:
            interruption.check()
            try:
                result = p.remedy()
                if not isinstance(result, tuple):
                    result = (True, result or "")
                success, text = result[:2]
                if len(result) > 2:  # the right button if it is still to do (e.g. install the local translator)
                    actions[key] = result[2]
            except interruption.Interrupted:
                raise
            except Exception as e:  # noqa: BLE001 - a failed fix does not stop the others
                success, text = False, str(e) if isinstance(e, (CheckError, adapter_unity.UnityError,
                                                                  BackendError)) else \
                    "%s: %s" % (type(e).__name__, e)
            handled[key] = (success, text)
            c.log(("  -> fixed: %s" if success else "  -> not done: %s") % text)
        success, text = handled[key]
        _record(c.state, key, p.signal, success, text)
        p.state = "fixed" if success else "failed"
        p.detail = text
        p.action = actions.get(key, p.action)


# --- results for the interface and the command line ----------------------------------------------------------

LABELS = {"fixed": "fixed", "failed": "to do (fix failed)",
             "already_tried": "to do (already fixed once, but it came back)", "postponed": "to fix with the game "
                                                                                             "closed",
             "to_do": "to do", "to_fix": "would be fixed automatically", "info": "please note"}


def lines(problems):
    """The summary for the log and the command line."""
    if not problems:
        return ["No problems found."]
    output = []
    for p in problems:
        output.append("[%s] %s" % (LABELS.get(p.state, p.state), p.message))
        if p.detail and p.state != "info":
            output.append("    %s" % p.detail)
    fixed_count = sum(p.state == "fixed" for p in problems)
    to_do = sum(p.state in TO_DO for p in problems)
    to_fix = sum(p.state in ("to_fix", "postponed") for p in problems)
    output.append("Problems fixed: %d, to do: %d%s." % (fixed_count, to_do, ", to fix with the game closed or "
                                                                                 "without read-only: %d" % to_fix
                                                             if to_fix else ""))
    return output


def as_outcome(problems, profile_path=None, title_text=None):
    """The outcome (outcome.Outcome) of a game's check, for the interface window: OK (nothing to do), PARTIAL
    (something to do), GAME_OPEN (fixes postponed). In extra: 'checks' (the problems as dictionaries),
    'game', 'folder', 'profile', 'fixed_count', 'to_do'."""
    profile = {}
    if profile_path:
        try:
            profile = _read_profile(profile_path)
        except (OSError, ValueError):
            profile = {}
    game = title_text or os.path.basename(os.path.normpath(profile.get("game_folder") or "")) or "the game"
    fixed_count = [p for p in problems if p.state == "fixed"]
    to_do = [p for p in problems if p.state in TO_DO]
    postponed_problems = [p for p in problems if p.state == "postponed"]
    actions = []
    for p in to_do:
        if p.action:
            actions.append(p.action)
    if any(p.state in ("failed", "already_tried") for p in to_do):
        actions.append("create_report")
    if postponed_problems:
        code, actions = "GAME_OPEN", ["close_game"] + actions
        reason = "The game is open: I'll apply the fixes when it's closed."
    elif to_do:
        code = "PARTIAL"
        reason = "After the last session of %s: %s, %d to do." % (game, _fixed_label(len(fixed_count)), len(to_do))
    else:
        code = "OK"
        reason = ("After the last session of %s: %s." % (game, _fixed_label(len(fixed_count))) if fixed_count else
                  "After the last session of %s: no problems." % game)
    return Outcome(code, reason, engine=profile.get("engine"), actions=actions,
                 extra={"checks": [p.as_dict() for p in problems], "game": game,
                        "folder": profile.get("game_folder"), "profile": profile_path,
                        "fixed_count": len(fixed_count), "to_do": len(to_do)})


def _fixed_label(n):
    return "1 problem fixed" if n == 1 else "%d problems fixed" % n


def error_problem(error):
    """The check of a game failed (unexpected error): a problem to do, with the report."""
    return Problem("ERROR", "error", "The check failed (%s: %s): you can create a report to send to whoever helps "
                                       "you with PatchSmith." % (type(error).__name__, str(error)[:200]),
                    action="create_report", state="to_do")


def last(profile_path):
    """The result of the last saved check: {when, fixed_count, to_do, problems} or {}."""
    data = read_state(profile_path).get("last")
    return data if isinstance(data, dict) else {}


def saved_outcome(profile_path):
    """The outcome of the last saved check (like as_outcome), or None if there is none."""
    data = last(profile_path)
    if not data:
        return None
    problems = []
    for d in data.get("problems") or []:
        if isinstance(d, dict) and d.get("message"):
            problems.append(Problem(d.get("code", "?"), d.get("severity", "info"), d["message"],
                                     safe=bool(d.get("safe")), signal=d.get("signal") or "",
                                     action=d.get("action") if d.get("action") in _actions() else None,
                                     state=d.get("state") if d.get("state") in STATES else "info",
                                     detail=d.get("detail") or "",
                                     extra={"sentences": d["sentences"]} if isinstance(d.get("sentences"), int)
                                           else {}))
    return as_outcome(problems, profile_path)


def _actions():
    from .outcome import ACTIONS
    return ACTIONS
