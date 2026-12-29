"""Translations given to someone else in one small file (shared_translation.py, gui_shared.py): export and use.

Usage: python -I test/test_shared_translation.py <empty_temp_folder>
Two PCs in the test folder (two folders of PatchSmith's data, two copies of the same fake game):
- the file: no original texts, no paths, no names; the texts with the user's data or that do not pass the checks are
  left out and counted; a round trip gives the same translations;
- files from strangers: damaged, cut, huge once unpacked, with the wrong types, of a newer version, with control
  characters; translations that add a tag, a placeholder, a command or a link are not used;
- the user's glossary comes before the file, also while playing; a "No" to the cost of the AI service is not a "No" to
  the file; without other translations "Remove the shared translation" gives the original files back;
- use: without a translator the file's texts go in the game and the rest stays; then the rest is translated; the
  corrections made by hand win; the translations never go into the memory of all the games; a text of a later version
  of the game is found in the file; Restore originals gives the same files back; "Remove the shared translation";
- Unity: the lines of XUnity's cache; texts met while playing, with no translator at all;
- the window: the questions, another game or language, the export, the list in "Fix translations"; the command line.
Fake translators (no network, no Ollama), no real game. PatchSmith's window opens for a few seconds.
"""
import gzip
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

import fake_web_game  # noqa: E402
import test_corrections as common  # noqa: E402
import test_gettext  # noqa: E402
import test_gui  # noqa: E402
import test_renpy  # noqa: E402
import test_unity  # noqa: E402
import test_web_archive as packed  # noqa: E402
from patchsmith import (adapter_unity, ai_service, auto as automatic, backend, cli, corrections,  # noqa: E402
                        glossary, gui, gui_shared, ollama, project, scan, shared_translation as shared, steam, stores,
                        theme, xunity_service)

OUTCOMES = []
REAL_CREATE = backend.create_backend
SALT = b"0123456789abcdef"
FP = "a" * 32
silent, read_file, wait_for = common.silent, common.read_file, common.wait_for


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def pc(base, name):
    """From here on PatchSmith is the one of another PC: its own profiles and translation memories."""
    project.DATA_ROOT = os.path.join(base, name)
    automatic.PROFILES_FOLDER = None
    os.makedirs(project.DATA_ROOT, exist_ok=True)


def translator(create):
    """The translator of every name, except "none" (the real one); create=None: not installed."""
    def _create(name, log=print):
        if name == "none":
            return REAL_CREATE(name, log)
        if create is None:
            raise backend.BackendError(backend.NOT_INSTALLED, "TRANSLATOR_MISSING")
        return create()
    automatic.create_backend = shared.create_backend = _create


def hashes(folder):
    output = {}
    for root, _dirs, files in os.walk(folder):
        for n in files:
            with open(os.path.join(root, n), "rb") as f:
                output[os.path.relpath(os.path.join(root, n), folder)] = hashlib.sha256(f.read()).hexdigest()
    return output


def web_game(folder, extra=(), title="Lantern Keeper"):
    fake_web_game.create(folder)
    data = json.loads(json.dumps(fake_web_game.TEXTS))
    data["title"] = title
    data["dialogues"] += [{"id": 50 + i, "text": t} for i, t in enumerate(extra)]
    with open(os.path.join(folder, *fake_web_game.TEXTS_FILE.split("/")), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return folder


def texts_of(value):
    if isinstance(value, dict):
        return [t for v in value.values() for t in texts_of(v)]
    if isinstance(value, list):
        return [t for v in value for t in texts_of(v)]
    return [value] if isinstance(value, str) else []


def shown(folder):
    """The texts of the web game now, in order."""
    return texts_of(read_file(os.path.join(folder, *fake_web_game.TEXTS_FILE.split("/"))))


def written(path, header=None, lines=(), raw=None):
    """A file made by someone else: header (some fields changed) and lines."""
    head = {"patchsmith": 1, "program": "0.4.0", "game": "Lantern Keeper", "engine": "", "steam": "", "from": "en",
            "to": "it", "texts": len(lines), "salt": SALT.hex()}
    head.update(header or {})
    data = b"".join(json.dumps(v).encode("utf-8") + b"\n" for v in [head] + list(lines)) if raw is None else raw
    with open(path, "wb") as f:
        f.write(gzip.compress(data))
    return path


def refused(path, message=shared.NOT_OURS):
    try:
        shared.read(path)
    except shared.SharedError as e:
        return str(e) == message
    return False


# --- the file ------------------------------------------------------------------------------------------------------

def test_files(base):
    f = shared.fingerprint
    check("the fingerprint does not change with the spaces around, the line breaks and the way accents are written",
          f("Caf\u00e9\nbar", SALT) == f("  Cafe\u0301\r\nbar ", SALT) and f("Cafe", SALT) != f("Caf\u00e9", SALT)
          and f("Cafe", SALT) != f("Cafe", b"another salt 123") and len(f("Cafe", SALT)) == 32)
    like = [shared._like(t, v) for t, v in ((" One\r\nTwo\n", "Uno\nDue"), ("a\rb\n\r\nc", "x\ny\n\nz"),
                                             ("One\nTwo", "Uno\nDue"), ("a\r\nb\r\nc", "x\ny"))]
    check("the spaces around and the kind of line breaks come back from the original (%r)" % like,
          like == [" Uno\r\nDue\n", "x\ry\n\r\nz", "Uno\nDue", "x\r\ny"])
    path = os.path.join(base, "file.patchsmith")
    good = shared.read(written(path, {"game": "A\nB\x07" + "x" * 500, "steam": "12a", "name": "ignored"},
                               [[FP, "Ciao"], ["b" * 32], ["c" * 32, "a\x00b"], ["d" * 32, "\ud800"],
                                ["e" * 32, "x" * (shared.MAX_TRANSLATION + 1)], [FP, "second"], ["f" * 32, 5]]))
    check("a good file: the known fields only, on one line; control characters, half characters, numbers, endless "
          "translations left out; the first of two with the same fingerprint",
          good.texts == {FP: "Ciao", "b" * 32: None} and good.header["game"].startswith("A B x")
          and len(good.header["game"]) <= shared.MAX_FIELD and good.header["steam"] == "" and "name" not in good.header)
    cases = {
        "not a gzip": b"PK\x03\x04 nothing", "empty": b"",
        "cut": open(written(path, None, [[FP, "Ciao " * 400]]), "rb").read()[:-12],
        "damaged": (lambda b: b[:40] + bytes([b[40] ^ 255]) + b[41:])(open(path, "rb").read())}
    ok = []
    for data in cases.values():
        with open(path, "wb") as out:
            out.write(data)
        ok.append(refused(path))
    check("not a file of PatchSmith, empty, cut, damaged: refused with one sentence", all(ok))
    ok = [refused(written(path, h, lines)) for h, lines in (
        ({"texts": 2}, [[FP, "Ciao"]]), ({"texts": 1}, [[FP, "a"], ["b" * 32, "b"]]), ({"texts": True}, [[FP]]),
        ({"texts": "1"}, [[FP]]), ({"texts": 0}, []), ({"salt": "zz"}, [[FP]]), ({"salt": 5}, [[FP]]),
        ({"to": "../../x"}, [[FP]]), ({"to": None}, [[FP]]), ({"from": "auto"}, [[FP]]),
        ({"patchsmith": True}, [[FP]]), (None, [{"a": 1}]), (None, [["short", "a"]]), (None, [[FP, "a", "b"]]),
        (None, [[[FP], "a"]]), (None, ["text"]))]
    ok += [refused(written(path, raw=raw)) for raw in (b"[]\n", b"5\n", b"{\n", b"\xff\xfe\n", b"[" * 100000)]
    check("wrong counts, types, languages, salt and lines: refused (%s)" % ok, all(ok))
    check("a newer version of the format: it says to update PatchSmith",
          refused(written(path, {"patchsmith": 2, "program": "9.1"}, [[FP]]), shared.NEWER % "9.1"))
    many = refused(written(path, {"texts": shared.MAX_TEXTS + 1}, [[FP]]), shared.TOO_BIG)
    long_line = refused(written(path, raw=b"[" + b" " * 30_000_000), shared.TOO_BIG)
    real, shared.MAX_UNPACKED = shared.MAX_UNPACKED, 100_000
    try:
        unpacked = refused(written(path, None, [[FP, "a" * 1000]] * 200), shared.TOO_BIG)
    finally:
        shared.MAX_UNPACKED = real
    real, shared.MAX_FILE = shared.MAX_FILE, 100
    try:
        on_disk = refused(path, shared.TOO_BIG)
    finally:
        shared.MAX_FILE = real
    check("too many texts, a line without an end, a content that becomes huge, a file too big: refused at once",
          many and long_line and unpacked and on_disk)


def test_checks(base):
    pc(base, "checks")
    profile = {"name": "checks", "game_folder": base, "source_language": "en", "target_language": "it", "file": [],
               "codes": []}
    path = os.path.join(automatic.profiles_folder(), "checks.json")
    scan.save_json(path, profile)
    checks = shared.Checks(project.Project(path, silent, test=True))
    good = [("Collect {0} <b>coins</b> now", "Raccogli ora {0} <b>monete</b>"), ("Start", "Inizia"),
            ("[Press any key]", "[Premi un tasto]"), ("It deals 25% damage", "Infligge il 25% dei danni"),
            ("First line\nsecond line", "Prima riga\nseconda riga"), ("Hello\\nNice to meet you", "Ciao\\nPiacere mio"),
            ("Visit www.example.com", "Visita www.example.com"), ("a < b", "a < b")]
    bad = [("Start the game", "Inizia <img src=x onerror=run()>"), ("Start the game", "Inizia {persistent.a}"),
           ("Start the game", "Inizia il gioco [run()]"), ("Start the game", "Inizia \\C[2]il gioco"),
           ("Collect {0} coins", "Raccogli monete"), ("Collect {0} coins", "Raccogli {0} {0} monete"),
           ("Start the game", "Inizia il gioco su www.example.com"),
           ("Start the game", "Vai su example.com per giocare"),
           ("Start the game", "Scrivi a me@example.org per giocare"), ("Start the game", "Inizia &lt;il gioco"),
           ("Buy 3 potions", "Compra 5 pozioni"), ("One line only here", "Una riga\nsola qui"),
           ("Start the game", "\u202eInizia il gioco"), ("Start the game", "Inizia\u2028il gioco"),
           ("Start the game", "Inizia il gioco %s"),
           ("Open the old door", "Открой старую дверь")]
    wrong = [t for t in good if checks.problems(*t)] + [t for t in bad if not checks.problems(*t)]
    check("good translations pass; codes lost, repeated or added, links, numbers, lines, another language do not %s"
          % wrong, not wrong)
    data = dict(profile, engine="renpy")
    scan.save_json(path, data)
    strict = shared.Checks(project.Project(path, silent, test=True))
    check("Ren'Py: what is in square brackets is read by the game, even a plain word",
          strict.problems("Hello there my friend", "Ciao [config] amico mio")
          and strict.problems("[name] is here", "[nome] è qui")
          and not strict.problems("[name] is here", "[name] è qui"))


# --- a game with text files ------------------------------------------------------------------------------------------

EXTRA = ["The old captain has not come back from the northern isles.", "Save folder: C:/Users/Zorblax/Lantern",
         "The well is dry until the spring rains come."]
LATER = "A new lighthouse has been built on the eastern cliff."


def test_web(base):
    pc(base, "pc-a")
    game_a = web_game(os.path.join(base, "games-a", "Lantern Keeper"), EXTRA + [LATER])
    os.environ["USERNAME"] = "Zorblax"
    translator(lambda: common.DictTranslator({LATER: "Un nuovo faro è stato costruito sulla scogliera orientale."},
                                             broken_words=()))
    path_a, done, _ = automatic.analyze_and_translate(game_a, "auto", "it", "local", silent)
    corrections.save(path_a, {EXTRA[0]: "Il vecchio Zorblax non è più tornato.",
                              "Quit to the desktop": "Torna al desktop"})
    file = os.path.join(base, "lantern.patchsmith")
    log = []
    counts = shared.export(path_a, file, log.append)
    with gzip.open(file, "rb") as f:
        content = f.read().decode("utf-8")
    memory = read_file(project.memory_path(read_file(path_a)))
    originals = [t for t in memory if t != "Lantern Keeper"]  # (the game's name is in the file)
    got = shared.read(file)
    check("export: only fingerprints and translations, no original, path, user name or program folder (%s)" % counts,
          done and originals and not [t for t in originals if t in content] and "Zorblax" not in content
          and "games-a" not in content and "pc-a" not in content and counts["personal"] == 2
          and counts["texts"] == len(got.texts) == len(memory) - 2 and got.header["game"] == "Lantern Keeper"
          and (got.header["from"], got.header["to"]) == ("en", "it"))
    salt = bytes.fromhex(got.header["salt"])
    check("export: the correction made by hand is in it, and each translation is found from its original",
          got.texts[shared.fingerprint("Quit to the desktop", salt)] == "Torna al desktop"
          and all(got.texts[shared.fingerprint(t, salt)] in (v, None) for t, v in memory.items()
                  if "Zorblax" not in t + v))
    again = os.path.join(base, "again.patchsmith")
    shared.export(path_a, again, silent)
    check("export: another file has other fingerprints, and no temporary file stays", shared.read(again).texts.keys().
          isdisjoint(got.texts) and not [n for n in os.listdir(base) if n.endswith(".tmp")])

    # the other PC: no translator installed, the game without the last text and with one of its own
    pc(base, "pc-b")
    own = "The baker opens at dawn, not before."
    game_b = web_game(os.path.join(base, "games-b", "Lantern Keeper"), EXTRA[2:] + [own])
    before = hashes(game_b)
    translator(None)
    log = []
    path_b, _, outcome = automatic.analyze_and_translate(game_b, "auto", "it", "local", log.append, shared=file)
    e = outcome["outcome"]
    now = shown(game_b)
    check("use without a translator: the file's translations are in the game, the rest stays as it was (%s, %s)"
          % (e.code, e.extra.get("received")),
          e.code == "TRANSLATOR_BLOCKED" and e.written and "Torna al desktop" in now
          and "Inizia una nuova partita" in now and own in now and e.remaining == 1
          and e.extra["received"]["covered"] == e.extra["received"]["texts"] - 1
          and read_file(path_b)["backend"] == "local"
          and shared.WITHOUT_TRANSLATOR in gui.outcomes.window(e, "translate")["text"]
          and gui.outcomes.window(e, "translate")["title"] == "Translation partially installed"
          and "The shared translation has %d of the game's %d texts." % (e.extra["received"]["covered"],
                                                                         e.extra["received"]["texts"])
          in gui.outcomes.window(e, "translate")["text"])
    memory_b = project.memory_path(read_file(path_b))
    machine = read_file(memory_b[:-5] + ".automatiche.json")
    check("they count as machine translations of this game, with a note of where they come from; nothing in the "
          "memory of all the games", machine == read_file(memory_b)
          and set(read_file(memory_b[:-5] + shared.FROM_SHARED)) == set(machine)
          and not [n for n in os.listdir(os.path.dirname(memory_b)) if n.startswith("comune.")])
    items = corrections.load(path_b)
    check("Fix translations: the list 'From a shared translation', not among those fixed by hand nor among those to "
          "translate again with everything", items.counts()["shared"] == len(machine) and items.counts()["by_hand"] == 0
          and [x.text for x in items.apply_filter("shared", "desktop")] == ["Quit to the desktop"]
          and corrections.texts_to_retranslate(items)[0] == [own])

    # with a translator: only what is missing
    rest = common.DictTranslator(broken_words=())
    translator(lambda: rest)
    path_b, done, outcome = automatic.analyze_and_translate(game_b, "auto", "it", "local", silent)
    check("the next Analyze and translate only asks the translator for the text the file does not have",
          done and rest.asked == [own] and own not in shown(game_b) and not outcome["outcome"].extra.get("received"))
    comune = os.path.join(os.path.dirname(memory_b), "comune.en-it.json")
    check("in the memory of all the games none of the file's translations",
          "Torna al desktop" not in (read_file(comune).values() if os.path.exists(comune) else ()))

    # an update of the game brings a text that the file has
    automatic.restore(game_b, silent)
    check("Restore originals: the folder as it was", hashes(game_b) == before)
    web_game(game_b, EXTRA[2:] + [own, LATER])
    updated = hashes(game_b)
    rest.asked = []
    path_b, done, outcome = automatic.analyze_and_translate(game_b, "auto", "it", "local", silent)
    check("a text of a later version of the game is found in the file (no request to the translator)",
          done and rest.asked == [] and "Un nuovo faro è stato costruito sulla scogliera orientale." in shown(game_b))

    # a correction, then the shared translation is taken out
    corrections.save(path_b, {"Quit to the desktop": "Esci e basta"})
    check("Fix translations: a correction leaves the list of the shared ones",
          "Quit to the desktop" not in [x.text for x in corrections.load(path_b).apply_filter("shared", "")])
    e = {}
    shared.remove_from_game(game_b, silent, outcome=e)
    left = read_file(memory_b)
    now = shown(game_b)
    check("Remove the shared translation: only the own translation and the correction stay, in the game too",
          set(left) == {own, "Quit to the desktop"} and "Esci e basta" in now and "Start a new game" in now
          and not os.path.exists(memory_b[:-5] + shared.RECEIVED)
          and not os.path.exists(memory_b[:-5] + shared.FROM_SHARED))
    automatic.restore(game_b, silent)
    check("Restore originals after it: the folder as it was", hashes(game_b) == updated)
    return file, game_a, path_a


def test_already_translated(base, file):
    """The file used on a game that already has machine translations and corrections."""
    pc(base, "pc-c")
    game = web_game(os.path.join(base, "games-c", "Lantern Keeper"), EXTRA[2:])
    translator(lambda: common.DictTranslator({"Quit to the desktop": "Vai al desktop"}, broken_words=()))
    path, _, _ = automatic.analyze_and_translate(game, "auto", "it", "local", silent)
    corrections.save(path, {"Start a new game": "Comincia"})
    memory = project.memory_path(read_file(path))
    old = read_file(memory)
    log = []
    automatic.analyze_and_translate(game, "auto", "it", "local", log.append, shared=file)
    now = read_file(memory)
    check("the file's translations take the place of the automatic ones, the correction made by hand stays",
          old["Quit to the desktop"] == "Vai al desktop" and now["Quit to the desktop"] == "Torna al desktop"
          and now["Start a new game"] == "Comincia" and "Comincia" in shown(game) and "Torna al desktop" in shown(game)
          and any("Your own corrections stay: 1" in line for line in log))
    newer = written(os.path.join(base, "newer.patchsmith"), None,
                    [[shared.fingerprint("Quit to the desktop", SALT), "Esci al desktop"]])
    automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=newer)
    check("a newer file of the same game takes the place of the first one", "Esci al desktop" in shown(game))
    shared.remove_from_game(game, silent)
    check("Remove the shared translation: the previous translations are back, in the game too (also after two files)",
          read_file(memory) == old and "Vai al desktop" in shown(game))
    automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=file)
    copy_dir = automatic.start_over(game, silent)
    check("Start over: the shared translation is set aside with the others",
          not [p for p in shared.paths(read_file(path)) if os.path.exists(p)]
          and any(n.endswith(shared.RECEIVED) for n in os.listdir(copy_dir)))
    # the file of another game, and one written to do harm
    other = written(os.path.join(base, "other.patchsmith"), {"game": "Another One"}, [[FP, "Ciao a tutti"]])
    log = []
    _, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "local", log.append, shared=other)
    e = outcome["outcome"]
    check("the file of another game: said in the outcome, nothing of it is kept, the game is translated as usual",
          e.code == "OK" and e.extra["received"]["covered"] == 0
          and shared.NOTHING_COVERED in gui.outcomes.window(e, "translate")["text"]
          and not os.path.exists(shared.paths(read_file(path))[0]))
    automatic.start_over(game, silent)
    lines = [[shared.fingerprint(t, SALT), v] for t, v in (
        ("Start a new game", "Inizia <script>run()</script>"), ("Quit to the desktop", "Esci: www.example.com"),
        ("Options and settings", "Impostazioni"))]
    harm = written(os.path.join(base, "harm.patchsmith"), None, lines)
    _, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=harm)
    now = "\n".join(shown(game))
    check("translations with a tag or a link of their own are not used, and the outcome says how many",
          "Impostazioni" in shown(game) and "script" not in now and "example.com" not in now
          and outcome["outcome"].extra["received"]["refused"] == 2
          and "2 of its translations aren't used" in gui.outcomes.window(outcome["outcome"], "translate")["text"])
    try:
        automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=written(
            os.path.join(base, "french.patchsmith"), {"to": "fr"}, [[FP, "Salut"]]))
        ok = False
    except shared.SharedError as error:
        ok = "French" in str(error) and "Italian" in str(error)
    check("a file for another language is refused, saying which one to choose", ok)


def test_offline_memory(base, file):
    """With the test translator everything stays in the test memory."""
    pc(base, "pc-d")
    game = web_game(os.path.join(base, "games-d", "Lantern Keeper"))
    automatic.create_backend = shared.create_backend = REAL_CREATE
    path, _, _ = automatic.analyze_and_translate(game, "auto", "it", "fake", silent, shared=file)
    names = os.listdir(os.path.dirname(project.memory_path(read_file(path))))
    check("test translator: the shared translation goes in the test memory only (%s)" % names,
          names and all(".prova." in n for n in names) and "Torna al desktop" in shown(game))


class Obedient(backend.Backend):
    """A translator that accepts instructions: it uses the terms of the user's glossary."""

    name, limited, uses_context = "test", False, True

    def __init__(self):
        self.asked = []

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        self.asked += lines
        return ["Frase tradotta con %s" % " ".join(((c or {}).get("glossary") or {"": "calma"}).values())
                for c in contexts or [None] * len(lines)]


def test_with_glossary(base):
    """The order: corrections made by hand, the user's glossary, the shared translation, the translator."""
    pc(base, "pc-g")
    slime = "The slime sleeps near the old gate."
    game = web_game(os.path.join(base, "games-g", "Lantern Keeper"), [slime])
    file = written(os.path.join(base, "g.patchsmith"), None, [[shared.fingerprint(t, SALT), v] for t, v in (
        (slime, "Il blob dorme vicino al vecchio cancello."), ("Quit to the desktop", "Torna al desktop"),
        ("Options and settings", "Impostazioni"))])
    translator(Obedient)
    path, _, _ = automatic.analyze_and_translate(game, "auto", "it", "local", silent)
    automatic.start_over(game, silent)
    profile = read_file(path)
    glossary.save(glossary.path(profile), {"slime": "melma", "Quit to the desktop": "Esci dal gioco"}, {})
    rest = Obedient()
    translator(lambda: rest)
    automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=file)
    now, again = shown(game), len(rest.asked)
    check("the user's glossary wins over the file, the rest of the file is used",
          "Esci dal gioco" in now and "Frase tradotta con melma" in now and "Impostazioni" in now)
    automatic.analyze_and_translate(game, "auto", "it", "local", silent)
    check("...at once, not with a second translation", len(rest.asked) == again)


def test_cost_refused(base):
    """With an AI service: "No" to the cost of the other texts, and the file's texts go in the game all the same."""
    pc(base, "pc-n")
    game = web_game(os.path.join(base, "games-n", "Lantern Keeper"))
    file = written(os.path.join(base, "n.patchsmith"), None,
                   [[shared.fingerprint("Quit to the desktop", SALT), "Torna al desktop"]])
    asked, sent, before = [], [], (ai_service.ASK, ai_service._opener)
    ai_service.ASK, ai_service._opener = lambda info: asked.append(info) or False, lambda *a, **k: sent.append(a)
    translator(lambda: ai_service.AIService(service="openai", key="test", model="small", log=silent))
    try:
        _, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "ai", silent, shared=file)
    finally:
        ai_service.ASK, ai_service._opener = before
    e = outcome["outcome"]
    window = gui.outcomes.window(e, "translate")
    check("'No' to the cost: nothing sent, the shared translation is in the game (%s)" % window["title"],
          len(asked) == 1 and not sent and "Torna al desktop" in shown(game) and e.written and e.remaining
          and "nothing was sent" in window["text"])


def test_removed_alone(base):
    """The shared translation was the only one: when it is removed, the game has its original files again."""
    rpg = packed.rpgmaker_files()
    makers = {
        "gettext": (lambda d: test_gettext.compass(d), [("New game", "Nuova partita"), ("Quit", "Esci")]),
        "Ren'Py": (lambda d: test_renpy.game(d, "rpy"), [("Stay in bed", "Resta a letto"),
                                                         (test_renpy.NIGHT, "Ti svegli nel cuore della notte.")]),
        "packed RPG Maker": (lambda d: packed.write(d, {**packed.ELECTRON, "resources/app.asar": packed.asar(
            {"www/" + n: v for n, v in rpg.items()})}), [(packed.LINES[0], "Buonasera. Il porto \u00e8 chiuso.")])}
    for i, (name, (make, table)) in enumerate(makers.items()):
        pc(base, "pc-r%d" % i)
        game = os.path.join(base, "games-r", "Harbor %d" % i)
        make(game)
        before = hashes(game)
        translator(None)
        file = written(os.path.join(base, "r%d.patchsmith" % i), None,
                       [[shared.fingerprint(t, SALT), v] for t, v in table])
        path, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "local", silent, shared=file)
        used, e = hashes(game) != before and outcome["outcome"].written, {}
        backend_name = read_file(path).get("backend")
        shared.remove_from_game(game, silent, outcome=e)
        now = {n: h for n, h in hashes(game).items() if n in before}
        check("%s: with no other translation, 'Remove the shared translation' gives the original files back" % name,
              used and now == before and len(hashes(game)) == len(before) and not e["outcome"].written)
        check("...and the profile keeps the translator that was chosen (%s)" % backend_name, backend_name != "none")


# --- Unity ---------------------------------------------------------------------------------------------------------

def unity_game(base, folder, name, texts):
    test_unity.create_game(folder)
    with open(os.path.join(folder, "Game_Data", "resources.assets"), "wb") as f:
        f.write(b"\x07\x00" + b"".join(struct.pack("<i", len(t)) + t.encode("ascii") + b"\x00" * (-len(t) % 4)
                                       for t in texts))
    path = os.path.join(automatic.profiles_folder(), name + ".json")
    scan.save_json(path, {"name": name, "game_folder": folder.replace(os.sep, "/"), "engine": "unity",
                          "source_language": "en", "target_language": "it", "backend": "local", "file": []})
    return path


def test_unity_game(base):
    texts = ["Start a new game", "Settings and options", "Back to the main menu"]
    test_unity.prepare_components(os.path.join(base, "components"))
    adapter_unity._compile_plugin = test_unity._fake_plugin
    adapter_unity.is_running = lambda *_a: False
    pc(base, "pc-a")
    game_a = os.path.join(base, "Unity-a", "Cave")
    path_a = unity_game(base, game_a, "cave", texts)
    translator(lambda: common.DictTranslator({"Settings and options": "Impostazioni e opzioni",
                                              "Back to the main menu": "Torna al menù principale"}, broken_words=()))
    automatic.unity_full(path_a, silent, backend="local")
    with open(adapter_unity._cache_path(game_a, "it"), "a", encoding="utf-8") as f:
        f.write("Hold {{A}} to leap=Tieni {{A}} per saltare\nTalk to the guard=Parla con la guardia\n"
                "Welcome back to the cave, Zorblax=Bentornato nella caverna, Zorblax\n")
    file = os.path.join(base, "cave.patchsmith")
    counts = shared.export(path_a, file, silent)
    check("Unity: the lines met while playing (XUnity's cache) are in the file too, not those with the player's name "
          "(%s)" % counts, counts["texts"] == 5 and counts["personal"] == 1)

    pc(base, "pc-b")
    game_b = os.path.join(base, "Unity-b", "Cave")
    path_b = unity_game(base, game_b, "cave", texts)
    translator(lambda: common.DictTranslator({"Settings and options": "Settaggi"}, broken_words=("menu",)))
    automatic.unity_full(path_b, silent, backend="local")
    translator(None)
    backend_b = shared.receive(path_b, file, silent, "local")
    outcome = {}
    automatic.unity_full(path_b, silent, backend=backend_b, outcome=outcome)
    cache = adapter_unity.xunity_cache_entries(game_b, "it")
    check("Unity: the cache has the file's translations, also in place of the automatic ones already there",
          backend_b == "none" and cache.get("Settings and options") == "Impostazioni e opzioni"
          and cache.get("Back to the main menu") == "Torna al menù principale"
          and outcome["outcome"].extra["received"]["covered"] == 3 and outcome["outcome"].remaining == 0
          and "Talk to the guard" not in cache)
    service = xunity_service.Service(path_b, common_port(), None, silent, backend=[], test=False)
    service._ready.set()
    one = service.answer("Talk to the guard", "en", "it")
    group = service.answer_group(["Hold {{A}} to leap", "Never seen before by anyone"], "en", "it")
    notes = shared.still_there(read_file(path_b), project.Project(path_b, silent).memory)
    check("Unity: a line met while playing gets the file's translation, without any translator (%s, %s)" % (one, group),
          one == (200, "Parla con la guardia") and group[0] == {"Hold {{A}} to leap": "Tieni {{A}} per saltare"}
          and "Talk to the guard" in notes)
    with open(adapter_unity._cache_path(game_b, "it"), "a", encoding="utf-8", newline="") as f:  # as XUnity does
        f.write("Talk to the guard=Parla con la guardia\r\nOther line \x85=Altra riga\r\n// comment\r\n")
    with open(adapter_unity._cache_path(game_b, "it"), "rb") as f:
        before = f.read()
    n = shared.remove(path_b, silent)
    with open(adapter_unity._cache_path(game_b, "it"), "rb") as f:
        after = f.read()
    lines = [r for r in after.split(b"\n") if r not in before.split(b"\n")]
    check("Unity: only the lines of the shared translation change in the cache, the others stay byte for byte (%s)"
          % lines, lines == [b"Settings and options=Settaggi"]
          and after.endswith("Other line \x85=Altra riga\r\n// comment\r\n".encode("utf-8")))
    cache = adapter_unity.xunity_cache_entries(game_b, "it")
    check("Unity: Remove the shared translation: the previous line is back, the others leave the cache (%d, %s)"
          % (n, sorted(cache)), n == 4 and cache.get("Settings and options") == "Settaggi"
          and "Talk to the guard" not in cache and "Back to the main menu" not in cache
          and cache.get("Start a new game") == "Inizia una nuova partita")


def test_unity_glossary(base):
    pc(base, "pc-ug")
    texts = ["Settings and options", "The slime sleeps near the gate", "Back to the main menu"]
    game = os.path.join(base, "Unity-g", "Cave")
    path = unity_game(base, game, "cave", texts)
    translator(Obedient)
    automatic.unity_full(path, silent, backend="local")
    profile = read_file(path)
    glossary.save(glossary.path(profile), {"slime": "melma", "Settings and options": "Preferenze", "Hope": "Speme"},
                  {})
    file = written(os.path.join(base, "ug.patchsmith"), None, [[shared.fingerprint(t, SALT), v] for t, v in (
        (texts[0], "Impostazioni e opzioni"), (texts[1], "Il blob dorme vicino al cancello"),
        (texts[2], "Torna al menu principale"), ("HOPE", "Speranza"), ("Go home", "Vai a casa"))])
    automatic.unity_full(path, silent, backend=shared.receive(path, file, silent, "local"))
    cache = adapter_unity.xunity_cache_entries(game, "it")
    memory = read_file(project.memory_path(profile))
    check("Unity: the cache has the translations made with the user's glossary, not the file's (%s)" % cache,
          [cache.get(t) for t in texts] == [memory.get(t) for t in texts] == [
              "Preferenze", "Frase tradotta con melma", "Torna al menu principale"])
    service = xunity_service.Service(path, common_port(), None, silent, backend=[], test=False)
    service._ready.set()
    answers = [service.answer(t, "en", "it") for t in ("HOPE", "Go home")]
    check("Unity: while playing, too (%s)" % answers, answers == [(200, "SPEME"), (200, "Vai a casa")])


def common_port():
    import test_xunity_service
    return test_xunity_service.free_port()


# --- the window and the command line ---------------------------------------------------------------------------------

def test_window(base, file, game_a, path_a):
    pc(base, "pc-w")
    game = web_game(os.path.join(base, "games-w", "Lantern Keeper"), EXTRA[2:])
    translator(None)
    root = tk.Tk()
    app = gui.App(root)
    chosen = {}
    gui_shared.filedialog = type("Dialogs", (), {
        "askopenfilename": staticmethod(lambda **k: chosen.get("open", "")),
        "asksaveasfilename": staticmethod(lambda **k: chosen.update(k) or chosen.get("save", ""))})
    windows, answers = common.WINDOWS, common.ANSWERS
    try:
        app.folder.set("")
        app._shared()
        no_folder = windows[-1][0]
        app.folder.set(game)
        app.a.set("it")
        answers[:] = ["export"]
        app._shared()
        check("Shared translation…: without a folder, and export without a translation, it says so",
              no_folder == "Missing folder" and windows[-1][0] == "No translation")
        app.a.set("fr")
        chosen["open"] = file
        answers[:] = ["use"]
        app._shared()
        wrong_language = windows[-1]
        app.a.set("it")
        chosen["open"] = written(os.path.join(base, "w.patchsmith"), {"game": "Space Miner"}, [[FP, "Ciao"]])
        answers[:] = ["use", None]
        app._shared()
        another_game = windows[-1]
        chosen["open"] = os.path.join(base, "games-w", "Lantern Keeper", "index.html")
        answers[:] = ["use"]
        app._shared()
        check("Use: another language and a file that is not one are refused, another game needs a yes",
              wrong_language[0] == "Shared translation not used" and "French" in wrong_language[1]
              and another_game[0] == "Another game?" and "Space Miner" in another_game[1]
              and another_game[2][0] == ("Cancel", None) and windows[-1][1] == shared.NOT_OURS and app.work is None)
        chosen["open"] = file
        answers[:] = ["use", "yes", None]
        del windows[:]
        app._shared()
        wait_for(app, root)
        check("Use: one question, no question about the translator that is not installed, then the outcome with the "
              "coverage (%s)" % [w[0] for w in windows],
              [w[0] for w in windows][:2] == ["Shared translation", "Use this translation?"]
              and '"Lantern Keeper"' in windows[1][1] and "The shared translation has" in windows[-1][1]
              and len(windows) == 3 and "Torna al desktop" in shown(game))
        outside = {}
        for code in ("it", "en"):
            app._change_ui(code)
            f = app._fix("shared")
            f.top.geometry("%dx%d" % f.top.minsize())
            outside[code] = test_gui._outside(f.top)
            if code == "it":
                f.close()
        check("Fix translations at its smallest: everything inside, also the button to remove them (%s)" % outside,
              not any(outside.values()))
        there = f.btn_remove.winfo_manager()
        lines = len(f.shown)
        answers[:] = ["yes", None]
        f.remove_shared()
        wait_for(app, root)
        g = app._fix()
        check("Fix translations: the list of the shared ones with the button to remove them; afterwards neither",
              there == "pack" and lines > 5 and "Start a new game" in shown(game)
              and (g is None or g.btn_remove.winfo_manager() == ""))
        if g is not None:
            g.close()
        pc(base, "pc-a")
        app.folder.set(game_a)
        chosen["save"] = os.path.join(base, "from-window.patchsmith")
        answers[:] = ["export", None]
        app._shared()
        wait_for(app, root)
        check("Export: the name proposed is the game's, the end says how many texts and how many left out",
              chosen["initialfile"] == "Lantern Keeper.it.patchsmith" and chosen["defaultextension"] == ".patchsmith"
              and windows[-1][0] == "Translation exported" and "name, an address or a path: 2" in windows[-1][1]
              and shared.read(chosen["save"]).header["game"] == "Lantern Keeper")
        out = os.path.join(base, "from-cli.patchsmith")
        code = cli.main(["export", game_a, out])
        again = cli.main(["export", os.path.splitext(os.path.basename(path_a))[0], out])
        check("command line: smith.py export, with the folder or the profile's name",
              (code or 0, again or 0) == (0, 0) and len(shared.read(out).texts) == len(shared.read(file).texts))
    finally:
        root.destroy()


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    automatic.GAME_SPACE = automatic.DATA_SPACE = 0
    steam.steam_folder = lambda: None
    stores.STORES = ()  # not the games of this PC
    ollama.folder = lambda: os.path.join(base, "ollama")
    ollama.state = lambda: "absent"
    ollama.recommended_model = lambda gb=None: ("4b", "test")
    theme.choose = common._choose
    theme.warn = theme.inform = theme.error = common._warn
    gui.SETTINGS = os.path.join(base, "settings.json")
    gui.App._initial_check = lambda self: None
    test_files(base)
    test_checks(base)
    file, game_a, path_a = test_web(base)
    test_already_translated(base, file)
    test_offline_memory(base, file)
    test_with_glossary(base)
    test_cost_refused(base)
    test_removed_alone(base)
    test_unity_game(base)
    test_unity_glossary(base)
    test_window(base, file, game_a, path_a)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
