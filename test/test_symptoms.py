"""Test of "Something wrong?" (symptoms.py): what the player sees in the game, its cause and the fix offered.

Usage: python -I test/test_symptoms.py <empty_temp_folder>
- the translation is not in the game, or it is in another copy of it;
- still in the original language: what the check finds and fixes, or the translation put back, with how to see it;
  a Unity game never started from its folder; a fix already made and not seen yet;
- phrases not translated: how many are left, what PatchSmith cannot read, the translation while playing turned off;
- letters that do not show: the translations written without them (è -> e'), and with all of them again, also in
  XUnity's lines (not those changed by hand); languages that cannot be written with common letters;
- the game closes: the crash found, otherwise "Restore originals".
Fake games, test data folder, no network, no real game.
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_web_game  # noqa: E402
import test_checks as helpers  # noqa: E402
from patchsmith import (adapter_unity, auto as automatic, checks, corrections, ollama, outcome,  # noqa: E402
                        project, scan, symptoms)
from patchsmith.characters import adapt_without  # noqa: E402

OUTCOMES = []
WEB = {"Start a new game": "Inizia una nuova partita", "Options and settings": "Opzioni e qualità",
       "Quit to the desktop": "Esci è finita", "You found a silver key under the stone.": "C'è una chiave: più in là…"}


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text, date=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    if date is not None:
        os.utime(path, (date, date))


def shown(e):
    """The window of the outcome."""
    return outcome.window(e, e.extra["operation"])


def actions(e):
    return [a for _, a in shown(e)["buttons"] if a]


def web_game(base, name):
    game = os.path.join(base, "games", name)
    rel = fake_web_game.create(game)
    with open(os.path.join(game, name + ".exe"), "wb") as f:
        f.write(b"MZ" + name.encode())
    path, _ = automatic.prepare(game, "en", "it", "google", silent)
    write(project.memory_path(checks._read_profile(path)), json.dumps(WEB, ensure_ascii=False))
    automatic.reapply(game, silent)
    return game, path, os.path.join(game, *rel.split("/"))


def test_not_in_the_game(base):
    game = os.path.join(base, "games", "Never")
    fake_web_game.create(game)
    e = symptoms.look(game, "original", silent)
    check("never translated: it says so, with \"Analyze and translate\"", "not in this game" in shown(e)["text"]
          and actions(e) == ["translate"])
    e = symptoms.look(game, "crash", silent)
    check("never translated, the game closes: it does not depend on PatchSmith", "doesn't depend" in e.reason
          and not actions(e))
    first, _path, _texts = web_game(base, "Lantern Copy")
    second = os.path.join(base, "elsewhere", "Lantern Copy")
    shutil.copytree(first, second)
    automatic.restore(second, silent)
    e = symptoms.look(second, "original", silent)
    check("the translated copy is another one: where it is", first.replace("\\", "/").lower() in e.reason.replace(
        "\\", "/").lower())


def test_web(base):
    game, path, texts = web_game(base, "Lantern Keeper")
    e = symptoms.look(game, "original", silent)
    window = shown(e)
    check("nothing wrong: the translation is put back, with how to see it", e.written and e.code in ("OK", "PARTIAL")
          and window["text"].startswith("PatchSmith found nothing wrong") and "Start the game" in window["text"])
    shutil.copyfile(texts + project.BACKUP_SUFFIX, texts)
    e = symptoms.look(game, "original", silent)
    check("the game put its files back: found, and fixed", e.extra["operation"] == "check"
          and "restored its original files" in shown(e)["text"] and "Inizia una nuova partita" in read(texts))

    e = symptoms.look(game, "untranslated", silent)
    left = e.reason.split("\n")[0]
    check("phrases left: how many, \"Analyze and translate\" and their list (%s)" % left,
          left.startswith("Phrases left without a translation: ") and actions(e) == ["translate", "fix"]
          and outcome.fixes_filter(e) == "remaining")
    profile = checks._read_profile(path)
    profile["texts_left_in"] = "code"
    e = symptoms._untranslated(path, profile, False)
    check("what PatchSmith leaves in the original language is said", automatic.LEFT_IN["code"] in e.reason)
    profile.update(engine="web-live", live="none")
    check("translation while playing turned off: said",
          outcome.LIVE["none"] in symptoms._untranslated(path, profile, False).reason)

    whole = read(texts)
    memory = read(project.memory_path(profile))
    e = symptoms.look(game, "letters", silent)
    check("letters: those of the translations that the game's texts don't have, with an example (%r)" % e.reason,
          "«è»" in e.reason and "à becomes a'" in e.reason and actions(e) == ["plain_letters"])
    e = symptoms.write_letters(game, True, silent)
    plain = read(texts)
    check("written without them; the saved translations stay as they are",
          "Esci e' finita" in plain and "C'e' una chiave: piu' in la'..." in plain and "Opzioni e qualita'" in plain
          and "Inizia una nuova partita" in plain and read(project.memory_path(profile)) == memory
          and "without these letters" in shown(e)["text"].split("\n")[0])
    automatic.reapply(game, silent)
    check("also when they are written again later", read(texts) == plain)
    e = symptoms.look(game, "letters", silent)
    check("letters again: already without them, they can be put back", actions(e) == ["all_letters", "restore"])
    e = symptoms.write_letters(game, False, silent)
    check("with all the letters again: the same files as before", read(texts) == whole
          and "missing_chars" not in checks._read_profile(path) and "all their letters" in shown(e)["text"])
    in_use = [open(os.path.join(game, *f["path"].split("/")), "rb")  # (Windows does not replace an open file)
              for f in checks._read_profile(path)["file"]]
    try:
        e = symptoms.write_letters(game, True, silent)
    finally:
        for f in in_use:
            f.close()
    check("the files in use: said, with \"Reapply\" (%s, %s)" % (e.code, actions(e)),
          e.code == "PERMISSIONS" and not e.written and actions(e) == ["reapply"] and read(texts) == whole)
    automatic.reapply(game, silent)
    check("and \"Reapply\" does what was asked", read(texts) == plain)
    symptoms.write_letters(game, False, silent)
    check("the gender of the characters only where the words change", symptoms.choices(game) == symptoms.SYMPTOMS)
    german = os.path.join(base, "german.json")
    scan.save_json(german, dict(checks._read_profile(path), target_language="de"))
    real, automatic.find_profile = automatic.find_profile, lambda _folder: german
    try:
        labels = dict((s, label) for label, s in symptoms.choices(game))
    finally:
        automatic.find_profile = real
    check("not in German", labels["names"] == "A name is wrong" and len(labels) == len(symptoms.SYMPTOMS))

    e = symptoms.look(game, "crash", silent)
    check("no crash found: \"Restore originals\" to know whether it is the translation", actions(e) == ["restore"]
          and "no trace of a crash" in e.reason)
    checks.crash_events = lambda since: [{"id": "7", "instant": time.time() + 5, "code": 1000, "app": "x.exe",
                                          "path": os.path.join(game, "Lantern Keeper.exe"), "text": ""}]
    try:
        e = symptoms.look(game, "crash", silent)
    finally:
        checks.crash_events = lambda since: []
    check("a crash in the Windows log: when, and \"Restore originals\"", e.extra["operation"] == "check"
          and "closed suddenly" in shown(e)["text"] and "restore" in actions(e))
    automatic.restore(game, silent)
    check("originals back as they were", json.loads(read(texts)) == fake_web_game.TEXTS)


def test_letters():
    profile = {"target_language": "it"}
    found = symptoms.special_letters(profile, {"Café": "Caffè", "Français": "Français", "Wait": "Aspetta…"})
    check("letters: not those of the game's own texts, nor of the names of the languages (%s)" % found, found == "è…")
    profile["target_language"] = "ru"
    found = symptoms.special_letters(profile, {"Start": "Начать «игру»"})
    check("Russian: only the signs, not the letters (%s)" % found, found == "«»")
    check("one that has no common letter stays, the others change all the same",
          adapt_without("è ♥ più", set("♥èù"), "it", partly=True) == "e' ♥ piu'"
          and adapt_without("è ♥", set("♥è"), "it") is None)
    check("letters that are not an accented one: ß, ł, ø, œ", adapt_without("Straße łódź øl cœur", set("ßłóźøœ"), "de")
          == "Strasse lodz ol coeur" and adapt_without("Начать", set("Нач"), "ru") is None)
    older = automatic.our_values({"name": "letters", "target_language": "de", "missing_chars": "ö"}, {"A": "schön"}, {})
    check("a line written without letters by an earlier version is still recognized as PatchSmith's (%s)" % older[0],
          older[0] == {"A": {"schön", "schoen", "schon"}} and corrections._written_as("schon", "schön", "de")
          and corrections._written_as("¿Que?", "¿Qué?", "es") and corrections._written_as("Que?", "¿Qué?", "es")
          and not corrections._written_as("schon gut", "schön", "de"))
    p = project.Project.__new__(project.Project)
    p.profile, p.memory = {"target_language": "it", "missing_chars": "è"}, {"a": "è così", "b": None}
    check("the translations for every engine, as they go into the game", p.for_game() == {"a": "e' così", "b": None})
    p.profile = {"target_language": "it"}
    check("without a choice they are the saved ones", p.for_game() is p.memory)


def test_no_common_letters(base):
    game, path, _texts = web_game(base, "Lantern Russian")
    profile = checks._read_profile(path)
    profile["target_language"] = "ru"
    write(project.memory_path(profile), json.dumps({"Start a new game": "Начать «новую» игру"}, ensure_ascii=False))
    scan.save_json(path, profile)
    e = symptoms._with(symptoms._letters(path, profile, False), "symptom")
    check("a language without common letters: it says so, with \"Restore originals\" (%s)" % e.reason,
          actions(e) == ["restore"] and "Russian" in e.reason)


def test_unity(base):
    game = os.path.join(base, "games", "Pixel")
    helpers.create_unity_game(game, "Pixel", "2022.3.10f1", "Studio Pixel", "Pixel")
    path = helpers.unity_profile("pixel-test", game, live="none")
    adapter_unity.install(game, "en", "it", "pixel-test", silent, local="none")
    profile = checks._read_profile(path)
    memory = {"The door is locked": "La porta è chiusa", "Hand line": "Riga è nostra", "Start": "Inizia",
              "Wait\u2026 it is open": "Aspetta\u2026 è aperta"}
    for end in (".json", ".automatiche.json"):
        write(project.memory_path(profile)[:-len(".json")] + end, json.dumps(memory, ensure_ascii=False))
    cache = adapter_unity._cache_path(game, "it")
    write(cache, "The door is locked=La porta è chiusa\nHand line=Riga è a mano\nStart=Inizia\n"
          "Wait\u2026 it is open=Aspetta\u2026 è aperta\n")
    old = time.time() - 600
    os.utime(os.path.join(game, *adapter_unity.MANIFEST.split("/")), (old, old))
    check("Unity: never started since the translation", checks.never_started(path))
    e = symptoms.look(game, "original", silent)
    check("Unity, still in the original language: this may not be the copy that was started",
          e.written and "started from this folder" in shown(e)["text"].split("\n")[0])
    log = os.path.join(game, *adapter_unity.BEPINEX_LOG.split("/"))
    write(log, "[Info   :   BepInEx] Chainloader startup complete\n", time.time() + 60)
    check("Unity: started", not checks.never_started(path))
    write(log, "[Info   :   BepInEx] Chainloader startup complete\n", time.time() - 300)
    symptoms.look(game, "original", silent)
    e = symptoms.look(game, "original", silent)
    check("Unity: still started, after the translation has been put back", not checks.never_started(path)
          and "found nothing wrong" in shown(e)["text"])
    os.remove(log)
    check("Unity: also without BepInEx's log", not checks.never_started(path))

    e = symptoms.look(game, "letters", silent)
    check("Unity: letters", actions(e) == ["plain_letters"] and "è becomes e'" in e.reason)
    e = symptoms.write_letters(game, True, silent)
    lines = read(cache)
    check("Unity: PatchSmith's lines without them, the one changed by hand stays", "La porta e' chiusa" in lines
          and "Riga è a mano" in lines and e.written)
    symptoms.write_letters(game, False, silent)
    check("Unity: and with all the letters again", "La porta è chiusa" in read(cache)
          and "Riga è a mano" in read(cache))

    write(log, "[Info   :   BepInEx] Chainloader startup complete\n[Warning: Unity Log] The character with Unicode "
               "value \\u00E8 was not found in the [Pixel SDF] font asset or any potential fallbacks.\n",
          time.time() + 60)
    e = symptoms.look(game, "letters", silent)
    check("Unity: the game says which letters it lacks: fixed", e.extra["operation"] == "check"
          and "La porta e' chiusa" in read(cache))
    e = symptoms.look(game, "letters", silent)
    check("Unity: asked again without playing: what has just been fixed", e.extra["operation"] == "check"
          and "Fixed automatically" in shown(e)["text"])
    write(log, "[Info   :   BepInEx] Chainloader startup complete\n", time.time() + 120)
    e = symptoms.look(game, "letters", silent)
    check("Unity: asked again after playing: the other choices", actions(e) == ["all_letters", "restore"])

    adapter_unity.is_running = lambda *_: True
    try:
        symptoms.write_letters(game, False, silent)
        stopped = False
    except adapter_unity.UnityError:
        stopped = True
    finally:
        adapter_unity.is_running = lambda *_: False
    check("Unity: the game opened in the meantime: nothing changes", stopped and "La porta e' chiusa" in read(cache)
          and checks._read_profile(path).get("missing_chars") == "è")
    symptoms.write_letters(game, False, silent)
    check("Unity: tried again: all the letters", "La porta è chiusa" in read(cache)
          and "missing_chars" not in checks._read_profile(path))
    lacks = "[Info   :   BepInEx] Chainloader startup complete\n[Warning: Unity Log] The character with Unicode " \
            "value \\u%s was not found in the [Pixel SDF] font asset or any potential fallbacks.\n"
    write(log, lacks % "00E8", time.time() + 180)
    e = symptoms.look(game, "letters", silent)
    check("Unity: the letters put back, and the game lacks them again: fixed again", "La porta e' chiusa" in read(cache)
          and "Fixed automatically" in shown(e)["text"])
    symptoms.write_letters(game, False, silent)
    write(log, lacks % "2026", time.time() + 240)
    symptoms.look(game, "letters", silent)
    check("Unity: a sign that the game lacks and its texts have", "Aspetta... è aperta" in read(cache))
    e = symptoms.write_letters(game, True, silent)
    check("Unity: without the letters too, that sign doesn't come back", "Aspetta... e' aperta" in read(cache)
          and "\u2026" in e.extra["note"])
    check("Unity: no crash", actions(symptoms.look(game, "crash", silent)) == ["restore"])
    checks.crash_events = lambda since: [{"id": "9", "instant": time.time() + 300, "code": 1000, "app": "Pixel.exe",
                                          "path": os.path.join(game, "Pixel.exe"), "text": ""}]
    try:
        e = symptoms.look(game, "crash", silent)
    finally:
        checks.crash_events = lambda since: []
    check("Unity: a crash that only the Windows log knows", "closed suddenly" in shown(e)["text"]
          and actions(e)[0] == "restore")


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    for env_var, name in (("TEMP", "temp"), ("TMP", "temp"), ("USERPROFILE", "user"), ("LOCALAPPDATA", "appdata"),
                          ("APPDATA", "appdata-roaming")):
        os.environ[env_var] = os.path.join(base, name)
        os.makedirs(os.environ[env_var], exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    os.environ["PATCHSMITH_DATA"] = project.DATA_ROOT
    automatic.PROFILES_FOLDER = None
    ollama.folder = lambda: os.path.join(base, "ollama")
    adapter_unity.is_running = lambda *_: False
    adapter_unity._compile_plugin = helpers._fake_plugin
    checks.crash_events = lambda since: []  # (not the real Windows log)
    helpers.prepare_components(os.path.join(base, "components"))
    for test in (test_not_in_the_game, test_web, test_no_common_letters, test_unity):
        try:
            test(base)
        except Exception as e:  # noqa: BLE001 - a broken test does not stop the others
            import traceback
            traceback.print_exc()
            check("%s: unexpected error (%s: %s)" % (test.__name__, type(e).__name__, e), False)
    test_letters()
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
