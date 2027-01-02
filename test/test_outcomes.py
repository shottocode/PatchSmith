"""Structured outcome of the operations (outcome.py), interface dialogs for each outcome and "Create report".

Usage: python -I test/test_outcomes.py <empty_temp_folder>
Only fake games created here (web, GameMaker, Unity Mono/IL2CPP/Localization) and the test translator or a Google
block written in a test services.json: no network, no real game. PatchSmith's data, the user folder and %TEMP% are
all in the test folder.
"""
import base64
import contextlib
import errno
import io
import json
import os
import stat
import sys
import time
import tokenize
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import fake_web_game  # noqa: E402
import test_gamemaker  # noqa: E402  (fake GameMaker game)
import test_unity  # noqa: E402  (fake Unity game and fake components)
from patchsmith import (__version__, adapter_unity, auto as automatic, backend, outcome, ollama,
                        project, report)  # noqa: E402
from patchsmith import detection, system  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def fingerprints(folder):
    """{relative path: (size, date)} of all the files: to see that nothing was touched."""
    output = {}
    for root, _, files in os.walk(folder):
        for f in files:
            s = os.stat(os.path.join(root, f))
            output[os.path.relpath(os.path.join(root, f), folder)] = (s.st_size, s.st_mtime_ns)
    return output


def unity_il2cpp_game(folder, tables=False, crc=0):
    """Fake Unity IL2CPP game; with tables=True also the English Unity Localization bundle and the Addressables
    catalog (crc: the value of m_Crc in the bundle options)."""
    test_unity.create_game(folder)
    os.rename(os.path.join(folder, "Game_Data", "Managed"), os.path.join(folder, "Game_Data", "unused"))
    os.makedirs(os.path.join(folder, "Game_Data", "il2cpp_data", "Metadata"))
    open(os.path.join(folder, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), "wb").write(
        b"\xaf\x1b\xb1\xfa" + b"\x00" * 64)
    open(os.path.join(folder, "GameAssembly.dll"), "wb").write(b"MZ fake")
    if tables:
        aa = os.path.join(folder, "Game_Data", "StreamingAssets", "aa")
        os.makedirs(os.path.join(aa, "StandaloneWindows64"))
        open(os.path.join(aa, "StandaloneWindows64", "localization-string-tables-english(en)_assets_all.bundle"),
             "wb").write(b"fake")
        options = '{"m_Hash":"8f2c","m_Crc":%d,"m_Timeout":0}' % crc
        json.dump({"m_LocatorId": "AddressablesMainContentCatalog", "m_InternalIds": [],
                   "m_ExtraDataString": base64.b64encode(b"\x07\x00" + options.encode("utf-16-le")).decode("ascii")},
                  open(os.path.join(aa, "catalog.json"), "w"))


def gamemaker_game(folder, italian=False):
    os.makedirs(os.path.join(folder, "Localization", "french"))
    for rel, text in (("Localization/english_ui.txt", test_gamemaker.UI),
                       ("Localization/english_npc.txt", test_gamemaker.NPC),
                       ("Localization/french/ui.txt", test_gamemaker.FR_UI)):
        open(os.path.join(folder, *rel.split("/")), "wb").write(text.encode("utf-8"))
    latin = set(chr(c) for c in range(32, 127)) | set("àèéùÀÈÉÙíóúÍÓÚ")
    open(os.path.join(folder, "data.win"), "wb").write(test_gamemaker.data_win([("fn_text", latin)]))
    open(os.path.join(folder, "Game.exe"), "wb").write(b"MZ")
    if italian:
        os.makedirs(os.path.join(folder, "Localization", "italian"))
        open(os.path.join(folder, "Localization", "italian", "ui.txt"), "wb").write(
            b"0 Combatti\r\n1 Cambia\r\n2 Cattura\r\n3 Fuggi\r\n4 Cosa deve fare \r\n5  ora?\r\n")


def outcome_of(dictionary):
    return dictionary.get("outcome") if isinstance(dictionary, dict) else None


def without_smith(text):
    return "smith.py" not in text and "python -I" not in text


class HalfTranslator(backend.Fake):
    """Test translator that does not translate the texts with 'lantern': they stay untranslated."""

    def translate_lines(self, lines, origin, dest_lang, **_):
        return ["" if "lantern" in r.lower() else "[it] " + r for r in lines]


def test_web(base):
    game = os.path.join(base, "web", "Lantern Keeper")
    fake_web_game.create(game)
    before = fingerprints(game)
    path, completed, d = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
    e = outcome_of(d)
    check("web translated: outcome OK, written, web engine, texts counted, previous values unchanged",
              completed and path and e and e.code == "OK" and e.written and e.engine == "web"
              and e.translated_items > 10 and e.remaining == 0)
    f = outcome.window(e, "translate")
    check("web translated: window 'Translation installed' (previously there was no window)",
              f["title"] == "Translation installed" and "Start the game" in f["text"]
              and "Translated texts: %d." % e.translated_items in f["text"] and f["buttons"] == [("OK", None)])

    d = {}
    done = automatic.reapply(game, silent, test=True, outcome=d)
    check("reapply: outcome OK and window 'Translation reapplied'", done and outcome_of(d).code == "OK"
              and outcome.window(outcome_of(d), "reapply")["title"] == "Translation reapplied")

    # game open: restore refused, no file touched
    real = system.game_open
    system.game_open = lambda c: True
    translated = fingerprints(game)
    d = {}
    try:
        done = automatic.restore(game, silent, outcome=d)
    finally:
        system.game_open = real
    e = outcome_of(d)
    f = outcome.window(e, "restore")
    check("restore with the game open: GAME_OPEN, no file touched, 'Try again'",
              not done and e.code == "GAME_OPEN" and fingerprints(game) == translated
              and f["title"] == "The game is open" and ("Try again", "close_game") in f["buttons"])

    d = {}
    check("restore: outcome OK, 'Originals restored'", automatic.restore(game, silent, outcome=d)
              and outcome_of(d).code == "OK" and outcome.window(outcome_of(d), "restore")["title"]
              == "Originals restored" and fingerprints(game).keys() == before.keys())
    d = {}
    automatic.restore(game, silent, outcome=d)
    check("restore again: ALREADY_ORIGINAL", outcome_of(d).code == "ALREADY_ORIGINAL"
              and outcome.window(outcome_of(d), "restore")["title"] == "Game already original")

    empty = os.path.join(base, "no-game")
    os.makedirs(empty)
    d = {}
    check("reapply without saved translations: NOTHING_TO_DO",
              not automatic.reapply(empty, silent, outcome=d) and outcome_of(d).code == "NOTHING_TO_DO")

    # some of the texts not translated: PARTIAL with the remaining texts to show (test translation memory from
    # scratch)
    with open(automatic.find_profile(game), encoding="utf-8") as f:
        os.remove(project.memory_path(json.load(f), test=True))
    real = automatic.create_backend
    automatic.create_backend = lambda name, log=print: HalfTranslator()
    try:
        _, completed, d = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
    finally:
        automatic.create_backend = real
    e = outcome_of(d)
    f = outcome.window(e, "translate")
    check("remaining texts: PARTIAL, written, with the first remaining originals and 'Show remaining'",
              not completed and e.code == "PARTIAL" and e.written and e.remaining > 0
              and any("antern" in t for t in e.remaining_examples) and ("Show remaining", "show_remaining")
              in f["buttons"] and f["title"] == "Translation partially installed"
              and "left untranslated: %d" % e.remaining in f["text"])
    check("remaining texts: readable list", "Texts left untranslated: %d" % e.remaining
              in outcome.remaining_text(e) and "- " in outcome.remaining_text(e))
    automatic.restore(game, silent)
    return game


def test_blocked_files(base):
    """Files of the game marked as read-only (written anyway, and marked again), in use or without space: which ones,
    why and what to do, and nothing counted as "texts to translate"."""
    game = os.path.join(base, "web-blocked", "Lantern Keeper")
    fake_web_game.create(game)
    every = [os.path.join(r, f) for r, _, names in os.walk(game) for f in names]

    def contents():
        return {p: open(p, "rb").read() for p in (os.path.join(r, f) for r, _, n in os.walk(game) for f in n)}

    before = contents()
    for p in every:
        os.chmod(p, stat.S_IREAD)
    path, completed, d = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
    e = outcome_of(d)
    with open(path, encoding="utf-8") as f:
        written = [os.path.join(game, *v["path"].split("/")) for v in json.load(f)["file"]]
    check("read-only files: translated all the same, and still read-only",
          completed and e.code == "OK" and e.translated_items > 10 and written
          and all(not os.stat(p).st_mode & stat.S_IWRITE for p in every if os.path.exists(p)))
    d = {}
    restored = automatic.restore(game, silent, outcome=d)
    check("read-only files: Restore originals puts back the same files, still read-only",
          restored and outcome_of(d).code == "OK" and contents() == before
          and all(not os.stat(p).st_mode & stat.S_IWRITE for p in every))
    for p in every:
        os.chmod(p, stat.S_IREAD | stat.S_IWRITE)

    in_use = [open(p, "rb") for p in written]  # (Windows does not replace a file that a program keeps open)
    try:
        d = {}
        done = automatic.reapply(game, silent, test=True, outcome=d)
    finally:
        for f in in_use:
            f.close()
    e = outcome_of(d)
    f = outcome.window(e, "reapply")
    check("every file in use: PERMISSIONS, with the file and 'Reapply', no text counted as to translate",
          not done and e.code == "PERMISSIONS" and not e.written and e.remaining == 0
          and os.path.basename(written[0]) in f["text"] and ("Reapply", "reapply") in f["buttons"]
          and "antivirus" in f["text"] and all(contents()[p] == before[p] for p in every))

    if len(written) > 1:
        with open(written[0], "rb"):
            d = {}
            done = automatic.reapply(game, silent, test=True, outcome=d)
        e = outcome_of(d)
        f = outcome.window(e, "reapply")
        check("one file in use: PARTIAL, only that one named, nothing left to translate",
              not done and e.code == "PARTIAL" and e.written and e.remaining == 0 and e.translated_items > 0
              and os.path.basename(written[0]) in f["text"] and "left untranslated" not in f["text"]
              and ("Reapply", "reapply") in f["buttons"])
        automatic.restore(game, silent)

    def full(*_a):
        raise OSError(errno.ENOSPC, "No space left on device")

    real, project.adapter_webjson.write_atomic = project.adapter_webjson.write_atomic, full
    try:
        d = {}
        automatic.reapply(game, silent, test=True, outcome=d)
    finally:
        project.adapter_webjson.write_atomic = real
    e = outcome_of(d)
    text = outcome.window(e, "reapply")["text"] if e else ""
    check("disk full: it says so, not to close the game", e and e.code == "PERMISSIONS" and "disk is full" in text
          and "Free up some space" in text and "antivirus" not in text)
    d = {}
    check("then Reapply writes everything", automatic.reapply(game, silent, test=True, outcome=d)
          and outcome_of(d).code == "OK")
    automatic.restore(game, silent)


def test_google_blocked(base, game):
    """Google paused because of a block (written in the test translators' state): no requests, clear outcome."""
    state = project.data_folder("services.json")
    now = time.time()
    with open(state, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "google": {"requests": [], "block": {
            "since": now - 60, "until": now + 86400, "level": 1, "kind": "cold", "http": 429,
            "detail": None, "disabled": False}}}, f)
    # the test translator's translation memory (.test.json) does not apply to Google: requests would be needed,
    # which the pause prevents before one is sent
    _, completed, d = automatic.analyze_and_translate(game, "auto", "it", "google", silent)
    e = outcome_of(d)
    f = outcome.window(e, "translate", local_ready=False, current="google")
    check("Google paused: TRANSLATOR_BLOCKED, with the reason and the local translator to install",
              not completed and e and e.code == "TRANSLATOR_BLOCKED" and "Google" in e.reason
              and not e.written and ("Install the local translator", "install_local") in f["buttons"]
              and f["title"] == "Translation interrupted")
    check("Google paused: no reference to the command line", without_smith(f["text"] + e.reason))
    f = outcome.window(e, "translate", local_ready=True, current="google")
    check("... with the local translator installed: 'Use the local translator'",
              ("Use the local translator", "use_local") in f["buttons"])
    os.remove(state)
    automatic.restore(game, silent)


def test_gamemaker_open(base):
    game = os.path.join(base, "gm", "GM Game")
    gamemaker_game(game)
    before = fingerprints(game)
    actual = system.game_open, project.game_open
    system.game_open = project.game_open = lambda c: True
    try:
        _, completed, d = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
    finally:
        system.game_open, project.game_open = actual
    e = outcome_of(d)
    f = outcome.window(e, "translate")
    check("GameMaker with the game open: GAME_OPEN, nothing written, no game file changed",
              not completed and e.code == "GAME_OPEN" and not e.written and fingerprints(game) == before
              and "reapply" in e.actions and f["title"] == "The game is open")

    italian = os.path.join(base, "gm-it", "GM Game")
    gamemaker_game(italian, italian=True)
    before = fingerprints(italian)
    path, completed, d = automatic.analyze_and_translate(italian, "auto", "it", "fake", silent)
    e = outcome_of(d)
    check("GameMaker with official Italian: OFFICIAL (with the lines for the question about the official language), "
              "nothing touched", not path and e.code == "OFFICIAL" and e.extra.get("official_language")
              and e.extra.get("lines") and fingerprints(italian) == before and "Italian" in e.reason)
    # if the official language escapes the first check, the search of the GameMaker files finds it
    _, d = automatic._prepare_gamemaker(italian, None, "auto", "it", detection.detect(italian), silent)
    e = outcome_of(d)
    f = outcome.window(e, "translate")
    check("GameMaker, target-language file: OFFICIAL with 'Translate anyway'", e.code == "OFFICIAL"
              and ("Translate anyway", "translate_anyway") in f["buttons"] and fingerprints(italian) == before)


def test_anticheat(base):
    """A game with an anti-cheat system is refused once for every engine, whatever the player asks for."""
    def files(folder, **contents):
        for rel, data in contents.items():
            path = os.path.join(folder, *rel.split("|"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(data)

    texts = json.dumps(fake_web_game.TEXTS).encode()
    games = {
        "mono": lambda g: test_unity.create_game(g),
        "il2cpp": lambda g: test_unity.create_il2cpp_game(g),
        "il2cpp-tables": lambda g: unity_il2cpp_game(g, tables=True),
        "unreal": lambda g: files(g, **{"Engine|Binaries|ThirdParty|x.dll": b"MZ", "Game.exe": b"MZ",
                                        "Game|Content|Paks|pakchunk0.pak": bytes(64)}),
        "xna": lambda g: files(g, **{"FNA.dll": b"MZ", "Game.exe": b"MZ"}),
        "gamemaker": gamemaker_game,
        "gamemaker-json": lambda g: files(g, **{"data.win": b"FORM" + bytes(60), "Game.exe": b"MZ",
                                                "strings|dialogue.json": texts}),
        "godot": lambda g: files(g, **{"game.pck": b"GDPC" + bytes(96), "Game.exe": b"MZ"}),
        "web": fake_web_game.create,
        "web-live": lambda g: files(g, **{
            "chrome_100_percent.pak": b"pak", "v8_context_snapshot.bin": b"v8", "resources|app|preload.js": b"//",
            "resources|app|main.js": b"new BrowserWindow({webPreferences: {contextIsolation: false, sandbox: false}})",
            "resources|app|gemshell-assets": b"GS02" + bytes(60)}),
        "unknown": lambda g: files(g, **{"game.exe": b"MZ", "strings|dialogue.json": texts}),
    }
    engines = {"mono": "unity", "il2cpp": "unity", "il2cpp-tables": "unity", "gamemaker-json": "gamemaker",
               "web-live": "web", "unknown": None}
    wrong = []
    for name, create in games.items():
        game = os.path.join(base, "anti-cheat", name, "Game " + name)
        create(game)
        open(os.path.join(game, "BEService.exe"), "wb").write(b"MZ")
        before = fingerprints(game)
        for options in ({}, {"force": True, "translate_anyway": True}):
            lines = []
            path, _, d = automatic.analyze_and_translate(game, "auto", "it", "fake", lines.append, **options)
            e = outcome_of(d)
            if path or e.code != "ANTICHEAT" or e.reason != automatic.REASON_ANTICHEAT or e.actions \
                    or e.engine != engines.get(name, name) or fingerprints(game) != before \
                    or automatic.find_profile(game) or any("== 2/3" in r for r in lines) \
                    or outcome.window(e)["title"] != "Game with anti-cheat":
                wrong.append((name, sorted(options), e.code, e.engine, e.actions))
    check("anti-cheat: ANTICHEAT for every engine (%d kinds of game), also with 'Translate anyway' and the "
          "experimental translation, no profile, nothing touched (%s)" % (len(games), wrong), not wrong)
    # translated before, then an update of the game adds the anti-cheat: "Reapply" (which the check after playing
    # presses on its own) must not touch it, and the way out is "Restore originals"
    wrong = []
    for name, create in (("web", fake_web_game.create), ("gamemaker", gamemaker_game)):
        game = os.path.join(base, "anti-cheat", "later", name, "Game " + name)
        create(game)
        automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
        open(os.path.join(game, "BEService.exe"), "wb").write(b"MZ")
        translated = next(p for p in project.find_info(game))
        data = open(translated, "rb").read()
        open(translated, "wb").write(data + b" ")  # (the update rewrote it)
        before, d = fingerprints(game), {}
        done = automatic.reapply(game, silent, test=True, outcome=d)
        _, _, again = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
        for e in (outcome_of(d), outcome_of(again)):
            window = outcome.window(e, "reapply")
            if done or e.code != "ANTICHEAT" or e.actions != ["restore"] or fingerprints(game) != before \
                    or 'press "Restore originals"' not in window["text"]:
                wrong.append((name, e.code, e.actions))
        open(translated, "wb").write(data)
        if not automatic.restore(game, silent):
            wrong.append((name, "not restored"))
    check("anti-cheat added by an update to a translated game: 'Reapply' changes nothing and proposes 'Restore "
          "originals', which works (%s)" % wrong, not wrong)
    italian = os.path.join(base, "anti-cheat", "official", "GM Game")
    gamemaker_game(italian, italian=True)
    open(os.path.join(italian, "BEService.exe"), "wb").write(b"MZ")
    before = fingerprints(italian)
    _, _, d = automatic.analyze_and_translate(italian, "auto", "it", "fake", silent)
    first = outcome_of(d)
    _, _, d = automatic.analyze_and_translate(italian, "auto", "it", "fake", silent, translate_anyway=True)
    check("anti-cheat with the official language in the game: first the official language, then (translate anyway) "
          "ANTICHEAT, nothing touched", first.code == "OFFICIAL" and first.extra.get("official_language")
          and outcome_of(d).code == "ANTICHEAT" and fingerprints(italian) == before)


def test_unity_games(base):
    test_unity.prepare_components(os.path.join(base, "components"))
    adapter_unity.is_running = lambda *_: False

    il2cpp = os.path.join(base, "il2cpp", "Game")
    unity_il2cpp_game(il2cpp)
    path, _, d = automatic.analyze_and_translate(il2cpp, "auto", "it", "fake", silent)
    e = outcome_of(d)
    m = adapter_unity.read_manifest(il2cpp) or {}
    check("Unity IL2CPP 64-bit without tables: BepInEx 6 and XUnity for IL2CPP installed, not NOT_SUPPORTED",
              path and e.code != "NOT_SUPPORTED" and e.engine == "unity"
              and set(m.get("components", ())) == {"bepinex6_il2cpp_x64", "xunity_bepinex6_il2cpp"})

    il2cpp_x86 = os.path.join(base, "il2cpp-x86", "Game")
    test_unity.create_il2cpp_game(il2cpp_x86, x86=True)
    before = fingerprints(il2cpp_x86)
    path, _, d = automatic.analyze_and_translate(il2cpp_x86, "auto", "it", "fake", silent)
    e = outcome_of(d)
    f = outcome.window(e, "translate")
    check("Unity IL2CPP 32-bit without tables: NOT_SUPPORTED with 'IL2CPP' and '32-bit' in the reason, nothing "
          "touched, 'Create report'",
              not path and e.code == "NOT_SUPPORTED" and "IL2CPP" in e.reason and "32-bit" in e.reason
              and fingerprints(il2cpp_x86) == before
              and ("Create report", "create_report") in f["buttons"] and "I haven't made any changes" in f["text"])

    # a Unity too new for BepInEx 6 (metadata 107, like ForgeTax on Unity 6000.5): nothing installed; if an earlier
    # version had already installed it (the 64-bit game above), "Restore originals" is proposed
    from patchsmith import components
    components.CATALOG["bepinex6_il2cpp_x64"]["metadata"] = (23, 106)
    try:
        too_new = os.path.join(base, "il2cpp-107", "Game")
        unity_il2cpp_game(too_new)
        results = []
        for game in (too_new, il2cpp):
            metadata = os.path.join(game, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat")
            open(metadata, "wb").write(b"\xaf\x1b\xb1\xfa" + (107).to_bytes(4, "little") + b"\x00" * 64)
            before = fingerprints(game)
            path, _, d = automatic.analyze_and_translate(game, "auto", "it", "fake", silent)
            results.append((path, outcome_of(d), fingerprints(game) == before))
        (path, e, same), (path2, e2, same2) = results
        check("Unity IL2CPP with metadata 107: NOT_SUPPORTED, BepInEx 6 and the version in the reason, nothing "
              "installed, no 'Restore originals'", not path and e.code == "NOT_SUPPORTED" and "BepInEx 6" in e.reason
              and "version 107" in e.reason and same and "restore" not in e.actions)
        check("...already installed by an earlier version: 'Restore originals' proposed, nothing touched",
              not path2 and e2.code == "NOT_SUPPORTED" and "Restore originals" in e2.reason
              and e2.actions[:1] == ["restore"] and same2)
    finally:
        components.CATALOG["bepinex6_il2cpp_x64"].pop("metadata")

    crc = os.path.join(base, "crc", "Game")
    unity_il2cpp_game(crc, tables=True, crc=2737410034)
    before = fingerprints(crc)
    path, _, d = automatic.analyze_and_translate(crc, "auto", "it", "fake", silent)
    e = outcome_of(d)
    check("Unity Localization with CRC: NOT_SUPPORTED because of the hash, not 'needs BepInEx 6', nothing touched",
              not path and e.code == "NOT_SUPPORTED" and "BepInEx 6" not in e.reason and "CRC" in e.reason
              and e.engine == "unity-localization" and fingerprints(crc) == before)

    anticheat = os.path.join(base, "anticheat", "Game")
    test_unity.create_game(anticheat)
    open(os.path.join(anticheat, "BEService.exe"), "wb").write(b"MZ")
    before = fingerprints(anticheat)
    path, _, d = automatic.analyze_and_translate(anticheat, "auto", "it", "fake", silent)
    e = outcome_of(d)
    check("Unity with anti-cheat: ANTICHEAT, nothing touched", not path and e.code == "ANTICHEAT"
              and fingerprints(anticheat) == before and outcome.window(e)["title"] == "Game with anti-cheat")

    mono = os.path.join(base, "mono", "Game")
    test_unity.create_game(mono)
    path, completed, d = automatic.analyze_and_translate(mono, "auto", "it", "fake", silent)
    e = outcome_of(d)
    f = outcome.window(e, "translate")
    check("Unity Mono (test): OK, XUnity installed, new phrases to Google, window with ALT+T and 'New phrases'",
              completed and e.code == "OK" and e.written and e.engine == "unity" and e.live == "google"
              and "ALT+T" in f["text"] and "New phrases while playing: XUnity, with free Google access" in f["text"])
    with open(path, encoding="utf-8") as fp:
        profile = json.load(fp)
    check("Unity profile: the chosen translator (no longer 'xunity-google') and the new phrases to "
              "PatchSmith's translator", profile.get("backend") == "fake" and profile.get("live") == "service")
    return mono


def test_exceptions():
    cases = [
        (adapter_unity.UnityError("The game is open: close it and try again.", "GAME_OPEN"), "GAME_OPEN"),
        (backend.BackendError(backend.NOT_INSTALLED, "TRANSLATOR_MISSING", command=backend.INSTALL_COMMAND),
         "TRANSLATOR_MISSING"),
        (backend.BackendError("Google is unavailable"), "TRANSLATOR_BLOCKED"),
        (PermissionError(13, "Accesso negato", "D:/game/file.json"), "PERMISSIONS"),
        (OSError(errno.ENOSPC, "No space left on device", "D:/game/file.json"), "ERROR"),
        (system.SysError("I'm having trouble checking if the game is open"), "GAME_OPEN"),
        (RuntimeError("The backup doesn't match"), "ERROR"),
        (KeyError("game_folder"), "ERROR"),
    ]
    codes = [outcome.from_exception(err).code for err, _ in cases]
    check("errors -> outcomes: game open, translator missing/stopped, permissions, known and unexpected errors",
              codes == [c for _, c in cases])
    f = outcome.window(outcome.from_exception(cases[4][0]), "translate")
    check("full disk: said in plain words, with nothing to report", "The disk is full" in f["text"]
          and "No space left" not in f["text"] and not any(a == "create_report" for _, a in f["buttons"]))
    unexpected = outcome.from_exception(KeyError("game_folder"))
    f = outcome.window(unexpected, "translate")
    check("unexpected error: 'Unexpected error (KeyError)' and 'Create report'",
              f["title"] == "Unexpected error" and "Unexpected error (KeyError)" in f["text"]
              and ("Create report", "create_report") in f["buttons"] and f["kind"] == "error")
    known_code = outcome.from_exception(RuntimeError("The backup doesn't match"))
    check("known error: its own message, without the type", not known_code.extra.get("unexpected")
              and "RuntimeError" not in outcome.window(known_code)["text"]
              and "backup" in outcome.window(known_code)["text"])
    absent = outcome.from_exception(cases[1][0])
    f = outcome.window(absent, "translate", local_ready=False, current="local")
    check("local translator not installed: 'Install the local translator', no commands",
              ("Install the local translator", "install_local") in f["buttons"] and without_smith(f["text"]))
    # DeepL without a key with the local translator already installed: "Install" would do nothing, we offer to use it
    no_key = outcome.from_exception(backend.BackendError("To use DeepL you need your key", "TRANSLATOR_MISSING"))
    f = outcome.window(no_key, "translate", local_ready=True, current="deepl")
    check("chosen translator not ready, local one installed: 'Use the local translator' (not 'Install')",
              ("Use the local translator", "use_local") in f["buttons"]
              and not any(a == "install_local" for _, a in f["buttons"]))
    f = outcome.window(absent, "translate", local_ready=True, current="local")
    check("local translator chosen but its model is missing: 'Install the local translator' stays",
              ("Install the local translator", "install_local") in f["buttons"])
    # operations that do not touch the game: no "Try again" (it would repeat the last operation on the game) nor advice
    # about the open game or the Program Files folder
    permissions = outcome.from_exception(PermissionError(13, "Accesso negato", "C:/User/Desktop/report.zip"))
    f = outcome.window(permissions, "report")
    check("report not created: its own window, with the reason, without 'Try again' or 'Create report'",
              f["title"] == "Report not created" and "Accesso negato" in f["text"] and f["kind"] == "error"
              and f["buttons"] == [("OK", None)] and "game" not in f["text"])
    f = outcome.window(permissions, "install")
    check("local translator install with locked files: without 'Try again' and without advice about the game",
              not any(a == "close_game" for _, a in f["buttons"]) and "Program Files" not in f["text"]
              and "Accesso negato" in f["text"])


def test_windows():
    """Every code has its own dialog: its own title, text without command line, valid buttons."""
    titles = {}
    for code in outcome.CODES:
        e = outcome.Outcome(code, "Motivo di prova.", engine="gamemaker", written=code in ("OK", "PARTIAL"),
                            translated_items=10, remaining=2 if code == "PARTIAL" else 0,
                            remaining_examples=["Start", "Quit"], actions=outcome._actions_for(code))
        f = outcome.window(e, "translate")
        titles[code] = f["title"]
        ok = f["text"] and without_smith(f["text"]) and f["buttons"][0] == ("OK", None) and \
            all(a is None or a in outcome.ACTIONS for _, a in f["buttons"]) and f["kind"] in (
                "info", "warning", "error")
        if not ok:
            check("window for %s" % code, False)
    check("one window per code, all with different titles", len(set(titles.values())) == len(titles))
    e = outcome.Outcome("PARTIAL", engine="gamemaker", written=True, translated_items=5, remaining=1,
                        remaining_examples=["Quit"],
                        extra={"added_language": {"name": "italiano", "is_set": True}})
    check("GameMaker with added language: the window says so", "new language for the game" in
              outcome.window(e)["text"] and "italiano" in outcome.window(e)["text"])
    e = outcome.Outcome("OK", engine="unity-localization", written=True, translated_items=3)
    check("Unity Localization: window with 'leave English selected'",
              "English" in outcome.window(e)["text"] and outcome.window(e)["title"] == "Translation installed")
    try:
        outcome.Outcome("INVENTED")
        check("unknown code rejected", False)
    except ValueError:
        check("unknown code rejected", True)
    e = outcome.Outcome("PARTIAL", remaining_examples=["t%d" % i for i in range(50)], remaining=50)
    check("at most 20 remaining examples; summary for the log", len(e.remaining_examples) == 20
              and e.summary().startswith("Result: PARTIAL"))
    # revision 0.16: left out of the game only translations the game could not show (rejected while writing):
    # "Fix translations" opens "Not written to the game" and the text names that list, not "Left untranslated"
    e = outcome.Outcome("PARTIAL", "A translation was not written because the game would not display it well.",
                        engine="gamemaker", written=True, translated_items=24, remaining=1,
                        remaining_examples=["VULTURE TOKEN"], actions=[], extra={"discarded": 1})
    f = outcome.window(e)
    check("only translations rejected by the game: 'Fix translations' on 'Not written to the game', text says so",
              outcome.fixes_filter(e) == "game" and ("Fix translations", "fix") in f["buttons"]
              and "\"Not written to the game\"" in f["text"] and "\"Left untranslated\"" not in f["text"])
    e = outcome.Outcome("PARTIAL", engine="gamemaker", written=True, translated_items=20, remaining=3,
                        remaining_examples=["A", "B"], actions=["use_local"], extra={"discarded": 1, "retried": 1})
    f = outcome.window(e, "reapply", local_ready=True, current="local")
    check("remaining texts and translations rejected by the game: 'Left untranslated', and the text also names "
              "the other list; one retried text in the singular", outcome.fixes_filter(e) == "remaining"
              and "Not written to the game" in f["text"]
              and "One text rejected by the checks has already been retried" in f["text"])


def test_report(base, mono):
    """Create report: the useful files are there, DeepL key and email are not (not even if they ended up in a log)."""
    key, email = "secret-key-1234567:fx", "secret.player@example.com"
    with open(project.data_folder("settings.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 2, "backend": "deepl", "deepl_key": key, "email_mymemory": email,
                   "theme": "auto", "folder": mono}, f)
    with open(project.data_folder("services.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "google": {"requests": []}}, f)
    logs = project.data_folder("logs")
    os.makedirs(logs, exist_ok=True)
    name = os.path.splitext(os.path.basename(automatic.find_profile(mono)))[0]
    log_file = os.path.join(logs, "20260101-120000-%s.log" % name)
    with open(log_file, "w", encoding="utf-8") as f:
        f.write("PatchSmith - Analysis and translation\nchiave usata per sbaglio: %s (%s)\nResult: OK\n"
                % (key, email.upper()))
    with open(automatic.find_profile(mono), encoding="utf-8") as f:
        text_problems = project.problems_path(json.load(f))  # the texts left untranslated, with the reason
    os.makedirs(os.path.dirname(text_problems), exist_ok=True)
    with open(text_problems, "w", encoding="utf-8") as f:
        json.dump({"Quit": {"reason": "rejected by the checks (not translated)", "where": "translation",
                            "attempts": 2}}, f)
    # logs of the game, of BepInEx and of Unity (company and product from app.info), crashes, live translator
    open(os.path.join(mono, "BepInEx", "LogOutput.log"), "w", encoding="utf-8").write(
        "[Message:   BepInEx] Chainloader startup complete\n")
    open(os.path.join(mono, "Game_Data", "app.info"), "w", encoding="utf-8").write("Fake Company\nFake Game")
    user = os.environ["USERPROFILE"]
    locallow = os.path.join(user, "AppData", "LocalLow", "Fake Company", "Fake Game")
    os.makedirs(locallow)
    open(os.path.join(locallow, "Player.log"), "w", encoding="utf-8").write("Mono path[0] = '%s'\n" % mono)
    open(os.path.join(locallow, "Player-prev.log"), "w", encoding="utf-8").write("NullReferenceException\n")
    crash = os.path.join(os.environ["TEMP"], "Fake Company", "Fake Game", "Crashes")
    for n, (folder, text) in enumerate((("Crash_old", "old"), ("Crash_new", "crash new"))):
        os.makedirs(os.path.join(crash, folder))
        open(os.path.join(crash, folder, "Player.log"), "w").write(text)
        os.utime(os.path.join(crash, folder), (time.time() - 100 + n * 50,) * 2)
    work = os.path.join(base, "ollama")
    os.makedirs(work)
    open(os.path.join(work, "servizio-xunity.log"), "w", encoding="utf-8").write(
        "x" * (report.MAX_BYTES + 1000) + "\n2026-10-18 ! traduzione interrotta\n")
    real = ollama.folder
    ollama.folder = lambda: work  # never the real logs of the local translator
    dest_lang = os.path.join(base, "Desktop")
    try:
        last = outcome.Outcome("PARTIAL", "Motivo", engine="unity", written=True, remaining=1,
                               remaining_examples=["Quit"])
        zip_ = report.create(mono, dest_lang, outcome=last)
        zip2 = report.create("", dest_lang)
    finally:
        ollama.folder = real
    check("report: a zip in the chosen folder", os.path.isfile(zip_) and os.path.dirname(zip_) == dest_lang
              and os.path.basename(zip_).startswith("PatchSmith-report-%s-" % name))
    with zipfile.ZipFile(zip_) as z:
        names = set(z.namelist())
        content = {n: z.read(n).decode("utf-8") for n in names}
    expected_list = {"summary.txt", "settings.json", "services.json", "detection.txt", "files.txt",
              "logs/" + os.path.basename(log_file), "profile/%s.json" % name, "game/BepInEx/LogOutput.log",
              "game/" + adapter_unity.CONFIG_XUNITY, "game/" + adapter_unity.CONFIG_BEPINEX,
              "game/patchsmith-unity.json", "local-translator/servizio-xunity.log", "unity/Player.log",
              "unity/Player-prev.log", "unity/crash-Crash_new-Player.log",
              "translations/" + os.path.basename(text_problems)}
    check("report: log, profile, settings, state, detection, BepInEx/XUnity, Unity, crashes, "
              "manifest, remaining texts with the reason (problemi.json)", expected_list <= names)
    files = content["files.txt"]
    check("report: the game's files in short (by extension, by folder, the largest with their first bytes), without "
          "PatchSmith's own files", files.startswith("Files: ") and "  .log" in files and "  Game_Data" in files
          and "Game_Data/app.info  46 61 6b 65" in files and "|Fake Company" in files and "patchsmith-" not in files)
    whole = "\n".join(content.values())
    check("report: no DeepL key or email (not even inside a log, even in uppercase)",
              key not in whole and email not in whole.lower() and "<removed>" in content["logs/" +
                                                                                       os.path.basename(log_file)])
    prefs = json.loads(content["settings.json"])
    check("report: settings without deepl_key and email, the rest is there",
              "deepl_key" not in prefs and "email_mymemory" not in prefs and prefs.get("backend") == "deepl")
    check("report: version and last outcome in the summary, most recent crash, end of the long log",
              __version__ in content["summary.txt"] and "PARTIAL" in content["summary.txt"]
              and content["unity/crash-Crash_new-Player.log"] == "crash new"
              and "traduzione interrotta" in content["local-translator/servizio-xunity.log"]
              and len(content["local-translator/servizio-xunity.log"]) < report.MAX_BYTES + 200)
    check("report: the user folder becomes %USERPROFILE% (even inside a JSON)",
              report.clean("log: %s\\AppData" % user, []) == "log: %USERPROFILE%\\AppData"
              and report.clean(json.dumps({"c": user}), []) == '{"c": "%USERPROFILE%"}'
              and user.lower() not in whole.lower())
    check("report even without a game folder (general data only)", os.path.isfile(zip2))
    cleaned = report.clean("GET https://api.mymemory.translated.net/get?q=Start&de=%s&x=%s" % (
        email.replace("@", "%40"), email.replace("@", "%40").upper()), [email, key])
    check("report: the email disappears even when written as in a web address (%40)",
              "secret" not in cleaned.lower() and cleaned.count("<removed>") == 2)


def test_live(mono):
    """Who receives the new lines while playing (Unity): Google, PatchSmith's translator (command of PatchSmith's
    plugin) or nobody (XUnity without a translator that answers)."""
    config = os.path.join(mono, *adapter_unity.CONFIG_XUNITY.split("/"))
    service = os.path.join(mono, *adapter_unity.SERVICE_CONFIG.split("/"))
    plugin = os.path.join(mono, *adapter_unity.SERVICE_PLUGIN.split("/"))
    with open(config, encoding="utf-8-sig") as f:
        original = f.read()
    results = [adapter_unity.live_translator(mono)]
    os.makedirs(os.path.dirname(plugin), exist_ok=True)
    open(plugin, "wb").write(b"fake")
    with open(service, "w", encoding="utf-8") as f:
        f.write('Argomenti=-I "smith.py" servizio-xunity --profilo "test.json" --porta 51234\n')
    results.append(adapter_unity.live_translator(mono))
    os.remove(plugin)
    with open(config, "w", encoding="utf-8") as f:
        f.write(original.replace("Endpoint=GoogleTranslateV2", "Endpoint=CustomTranslate"))
    results.append(adapter_unity.live_translator(mono))
    with open(config, "w", encoding="utf-8") as f:
        f.write(original)
    os.remove(service)
    results.append(adapter_unity.live_translator(os.path.dirname(mono)))  # folder without XUnity
    e = outcome.Outcome("OK", engine="unity", written=True, translated_items=5, live="local")
    check("new phrases while playing: Google, PatchSmith's translator, nobody (and None without XUnity)%s" % (
        "" if results == ["google", "service", "none", None] else ": %s" % results),
              results == ["google", "service", "none", None]
              and "New phrases while playing: PatchSmith, with the local translator (on your PC)."
              in outcome.window(e)["text"])
    e = outcome.Outcome("OK", engine="unity", written=True, translated_items=5, live="none",
                        actions=["install_local"], extra={"live_note": "no_translator"})
    f = outcome.window(e, local_ready=False, current="google")
    check("new phrases without a translator: the window explains it and offers 'Install the local translator'",
              "New phrases while playing: none" in f["text"]
              and outcome.LIVE_NOTES["no_translator"] in f["text"]
              and ("Install the local translator", "install_local") in f["buttons"])


def test_command_line(base):
    """The messages talk about the interface's buttons: only the command line writes the command to fix it
    (under the error, and in 'smith servizi' for a disabled translator)."""
    from patchsmith import cli
    real = automatic.analyze_and_translate

    def without_local(*_a, **_k):
        raise backend.BackendError(backend.NOT_INSTALLED, "TRANSLATOR_MISSING", command=backend.INSTALL_COMMAND)

    automatic.analyze_and_translate = without_local
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            code = cli.main(["auto", base, "--backend", "fake"])
    finally:
        automatic.analyze_and_translate = real
    text = output.getvalue()
    check("command line: the error and below it the command to fix it (exit code 1)",
              code == 1 and "ERROR: The local translator is not installed" in text
              and "From the command line: python -I smith.py local --install" in text)
    state = project.data_folder("services.json")
    now = time.time()
    with open(state, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "google": {"requests": [], "block": {
            "since": now - 60, "until": now + 86400, "level": 3, "kind": "cold", "http": 429,
            "detail": None, "disabled": True}}}, f)
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            code = cli.main(["servizi"])
    finally:
        os.remove(state)
    text = output.getvalue()
    check("'smith servizi': for disabled Google the command to reactivate it (and the button in the message)",
              code == 0 and "python -I smith.py services --reset google" in text and "Reactivate" in text
              and "--reset deepl" not in text)


def test_corrupted_profiles(base):
    """A file in profiles/ that is not a game profile (e.g. a list) is skipped like an unreadable one: it does not
    block the search for the game profile (nor the interface, which does it before every operation)."""
    broken = os.path.join(automatic.profiles_folder(), "broken.json")
    with open(broken, "w", encoding="utf-8") as f:
        json.dump(["non", "un", "profile"], f)
    try:
        names = [os.path.basename(p) for p, _ in automatic.list_profiles()]
        located = automatic.find_profile(os.path.join(base, "web", "Lantern Keeper"))
        check("broken profile (a list): skipped, the others are still found",
                  "broken.json" not in names and names and located)
    except Exception as e:  # noqa: BLE001
        check("broken profile (a list): skipped (%s: %s)" % (type(e).__name__, e), False)
    finally:
        os.remove(broken)


def test_ui_texts():
    """No text that reaches the interface refers to the command line: 'smith.py' only in cli.py, in the path of the
    service for XUnity and in the commands reserved for the command line (attribute 'command')."""
    folder = os.path.join(os.path.dirname(HERE), "patchsmith")
    found = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".py") or name == "cli.py":
            continue
        with open(os.path.join(folder, name), "rb") as f:
            source = f.read()
        lines = source.decode("utf-8").splitlines()
        for t in tokenize.tokenize(io.BytesIO(source).readline):
            if t.type != tokenize.STRING or ("smith.py" not in t.string and "python -I" not in t.string):
                continue
            line = lines[t.start[0] - 1]
            if t.string.strip("\"'") == "smith.py" or "command" in line.lower():
                continue
            if t.start[0] > 1 and lines[t.start[0] - 2].strip().startswith(("def ", "class ")):
                continue  # docstring
            found.append("%s:%d" % (name, t.start[0]))
    check("interface texts without 'smith.py' (outside cli.py)%s" % (
        ": " + ", ".join(found) if found else ""), not found)
    from patchsmith import limiter
    lim = limiter.Limiter("google", log=None, path=os.path.join(project.data_folder(), "test-state.json"),
                                current_time=lambda: 1_000_000.0)
    for _ in range(4):
        message = lim.blocked(429)
    check("limiter: block and disable messages with the 'Reactivate' button, without commands",
              "Reactivate" in message and "Reactivate" in lim.pause() and without_smith(message + lim.pause()))


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    # PatchSmith's data, the user folder and %TEMP% in the test folder (even when run on its own)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = None
    for d in ("profiles", "memory"):
        os.makedirs(os.path.join(project.DATA_ROOT, d))
    for env_var, rel in (("USERPROFILE", "user"), ("TEMP", "user/Temp"), ("TMP", "user/Temp"),
                           ("LOCALAPPDATA", "user/AppData/Local"), ("APPDATA", "user/AppData/Roaming")):
        os.environ[env_var] = os.path.join(base, *rel.split("/"))
        os.makedirs(os.environ[env_var], exist_ok=True)
    for v in ("PATCHSMITH_DEEPL", "PATCHSMITH_EMAIL"):
        os.environ.pop(v, None)
    report.desktop_folder = lambda: os.path.join(base, "Desktop")  # never the real Desktop
    game = test_web(base)
    test_blocked_files(base)
    test_google_blocked(base, game)
    test_gamemaker_open(base)
    test_anticheat(base)
    mono = test_unity_games(base)
    test_exceptions()
    test_windows()
    test_report(base, mono)
    test_live(mono)
    test_corrupted_profiles(base)
    test_command_line(os.path.join(base, "web", "Lantern Keeper"))
    test_ui_texts()
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
