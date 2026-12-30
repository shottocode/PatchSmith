"""The texts of a Unity game and their languages (unity_objects.py, unity_texts.py): which strings of its files are for
the player, the language to translate from, a game that already has the player's language, the texts too short to recognize.

Usage: python -I test/test_unity_texts.py <empty_temp_folder>
Only fake games created here, with real lists of objects (see fake_unity.py): no network, no real game.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import fake_unity as fake  # noqa: E402
import test_unity  # noqa: E402
from patchsmith import (adapter_unity, auto as automatic, language, official_language, project, steam,  # noqa: E402
                        unity_objects, unity_texts)

CHECKS = []
SENTENCES = {
    "en": "You have found the key number %d in the old house",
    "it": "Hai trovato la chiave numero %d nella vecchia casa di mio nonno",
    "de": "Du hast den Schlüssel Nummer %d in dem alten Haus gefunden und er ist nicht mein",
    "fr": "Vous avez trouvé la clé numéro %d dans la vieille maison et elle est pour vous",
    "es": "Has encontrado la llave número %d en la casa vieja y es para el abuelo"}
WORDS = [("Settings", "Impostazioni", "Einstellungen", "Options graphiques", "Ajustes"),
         ("Continue", "Riprendi", "Fortsetzen", "Reprendre", "Seguir"),
         ("Quit", "Esci", "Beenden", "Quitter", "Salir")]
ORDER = ("en", "it", "de", "fr", "es")


def check(name, condition):
    CHECKS.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def component(texts, class_=114):
    """An object of the game: its header, then its strings."""
    return class_, None, b"\x00" * 28 + fake.serialized_strings(texts)


def sentences(code, count, first=0):
    return [SENTENCES[code] % n for n in range(first, first + count)]


def game(folder, files, code=()):
    """Fake Unity game with these files in Game_Data: {name: bytes}, and these strings in its code."""
    test_unity.create_game(folder)
    data = os.path.join(folder, "Game_Data")
    with open(os.path.join(data, "Managed", "Assembly-CSharp.dll"), "wb") as f:
        f.write(fake.dll(list(code) or ["Not_a_text"]))
    for name, content in files.items():
        os.makedirs(os.path.dirname(os.path.join(data, *name.split("/"))), exist_ok=True)
        with open(os.path.join(data, *name.split("/")), "wb") as f:
            f.write(content)
    unity_texts.forget()
    return folder


def assets(objects, trees=False, **options):
    if trees:  # (what is in the type trees doesn't matter here, only that they are skipped)
        objects = [(class_, fake._TABLE_TREE, content) for class_, _, content in objects]
    return fake.serialized_file(objects, trees=trees, **options)


def read(folder, log=silent):
    return adapter_unity.game_texts(adapter_unity.analyze(folder), log)


def texts(folder, origin="en", log=silent):
    return adapter_unity.extract_texts(folder, adapter_unity.analyze(folder), origin, log)


def test_objects(base):
    """Only the objects that can have texts for the player are read."""
    names = [component(["Hero run fast", "Door opens slowly"], class_) for class_ in (1, 74, 48, 91)]
    wanted = component(["Open the red door", "The bridge is closed today"])
    old_text = component(["Beware of the dog"], 102)
    file = [names[0], wanted, names[1], names[2], old_text, names[3], fake.text_asset("intro", "Once upon a time")]
    expected = ["Open the red door", "The bridge is closed today", "Beware of the dog", "Once upon a time"]
    technical = ["Hero run fast", "Door opens slowly"]
    loose = game(os.path.join(base, "loose"), {"resources.assets": assets(file)})
    found = texts(loose)
    check("the names of objects, animations, shaders and controllers are not texts (%s)" % found,
          all(t in found for t in expected) and not any(t in found for t in technical))
    for compression in (None, "lz4", "lzma"):
        packed = fake.bundle([("CAB-one", assets(file, trees=True)), ("CAB-one.resS", b"\x07" * 5000)],
                             compression=compression, block=512)
        folder = game(os.path.join(base, "bundle-%s" % compression), {"StreamingAssets/story.bundle": packed})
        found = texts(folder)
        check("the same in a bundle (%s)" % (compression or "not compressed"),
              all(t in found for t in expected) and not any(t in found for t in technical))
    for version in (22, 23):
        data = assets(file, version=version)
        objects = unity_objects.objects_with_texts(lambda p, n, data=data: data[p:p + n])
        check("version %d of the files: the list of objects is read (%s)" % (version, objects and len(objects)),
              objects is not None and len(objects) == 3)
    unknown = game(os.path.join(base, "unknown"), {"resources.assets": fake.serialized_strings(expected + technical)})
    check("a file whose list can't be read is read whole", all(t in texts(unknown) for t in expected + technical))
    cut = assets(file)
    for size in (30, 60, 200, len(cut) - 40):
        broken = game(os.path.join(base, "cut-%d" % size), {"resources.assets": cut[:size]})
        texts(broken)
    check("a file cut short: no crash", True)


def test_mixed(base):
    """All the languages in one object, the translations of a text one after the other (as in I2 Localization)."""
    rows = []
    for n in range(200):
        rows += [SENTENCES[c] % n for c in ORDER]
        if n % 20 == 10:
            rows += WORDS[(n // 20) % 3]
    rows += [SENTENCES["it"] % n for n in range(1000, 1300)]  # more Italian than English
    folder = game(os.path.join(base, "mixed"), {"resources.assets": assets([component(rows)])})
    found = read(folder)
    check("five languages: it is translated from English, not from the one with the most sentences (%s, %s)" % (
        found.source(), dict(found.sentences())), found.source()[0] == "en")
    check("it already has Italian, German... and not Portuguese, Russian or Japanese",
          [found.has(c) for c in ("it", "de", "fr", "es", "pt", "ru", "ja")] == ["it", "de", "fr", "es", None, None,
                                                                                None])
    english = texts(folder)
    check("texts from English: only the English ones, also the single words (%s)" % [t for t in english if len(t) < 20],
          len(english) == 203 and all(r[0] in english for r in WORDS))
    italian = texts(folder, "it")
    check("texts from Italian: only the Italian ones, also the single words (%s)" % [t for t in italian if len(t) < 20],
          len(italian) == 503 and all(r[1] in italian for r in WORDS))


def test_identifiers(base):
    """Rows that begin with an identifier, some with a note for the translators (in English) before the texts."""
    short = {"en": "Item %s", "it": "Oggetto %s", "de": "Ding %s", "fr": "Objet %s", "es": "Objeto %s"}
    rows, names = [], [chr(65 + n // 26) + chr(97 + n % 26) for n in range(60)]
    for n in range(240):
        rows.append("MENU_TEXT_%d" % n)
        if n % 2:
            rows.append("Make it clear that this is the number %d of the list" % n)
        rows += [short[c] % names[n // 4] for c in ORDER] if n % 4 < 2 else [SENTENCES[c] % n for c in ORDER]
    folder = game(os.path.join(base, "notes"), {"resources.assets": assets([component(rows)])})
    found = [t for t in texts(folder) if len(t) < 14]
    check("rows with an identifier, with and without a note: the short English texts, and only them (%d, %s)" % (
        len(found), found[:3]), found == [short["en"] % x for x in names])


def test_japanese(base):
    """Names in Japanese often have no kana: they are not Chinese."""
    names = ["時空の支配者", "開発者用設定変更", "最終決戦開始時刻", "全国大会出場記録", "敵に10ダメージを与えます"]
    sentences_ja = ["%d番目の鍵を古い家で見つけました" % n for n in range(300)]
    english = sentences("en", 70)
    folder = game(os.path.join(base, "japanese"), {"resources.assets": assets(
        [component(sentences_ja + names * 30), component(english)])})
    found = read(folder)
    check("a Japanese game: from Japanese, and it has no Chinese (%s, %s)" % (found.source(), dict(found.sentences())),
          found.source()[0] == "ja" and found.has("zh-TW") is None and found.has("zh-CN") is None)
    japanese = texts(folder, "ja")
    check("its names, with and without kana or numbers, are texts to translate",
          all(t in japanese for t in names) and len(japanese) == 300 + len(names))


def test_limits(base):
    """Very large objects are read in pieces, and "Stop" works while the texts are looked at."""
    many = sentences("en", 900)
    old, unity_objects._PIECE = unity_objects._PIECE, 20000
    try:
        for name, files in (("loose", {"resources.assets": assets([component(many)])}),
                            ("packed", {"StreamingAssets/a.bundle": fake.bundle(
                                [("CAB-a", assets([component(many)], trees=True))], compression="lz4", block=5000)})):
            folder = game(os.path.join(base, name), files)
            check("an object larger than a piece (%s): all its texts" % name, set(many) <= set(texts(folder)))
    finally:
        unity_objects._PIECE = old
    folder = game(os.path.join(base, "stop"), {"resources.assets": assets(
        [component(sentences("en", 40, first=40 * n)) for n in range(50)])})
    found, calls, real = read(folder), [], unity_texts.interruption.check
    unity_texts.interruption.check = lambda: calls.append(1)
    try:
        found.sentences()
        recognizing = len(calls)
        found.texts("en", silent)
    finally:
        unity_texts.interruption.check = real
    check("Stop is looked at for each object, while recognizing and while choosing (%d, %d)" % (
        recognizing, len(calls) - recognizing), recognizing >= 50 and len(calls) - recognizing >= 50)
    data = bytearray(assets([component(many[:5])]))
    place = data.index((1).to_bytes(8, "little") + (0).to_bytes(8, "little"))
    data[place + 8:place + 16] = (2 ** 63 - 5).to_bytes(8, "little")
    damaged = game(os.path.join(base, "damaged"), {"resources.assets": bytes(data), "level0": assets(
        [component(many[5:9])])})
    check("a position beyond any file: that file is left out, the others are read",
          set(many[5:9]) <= set(texts(damaged)))


def test_separate(base):
    """An object for each language."""
    files = {"resources.assets": assets([component(sentences(c, 160) + [r[k] for r in WORDS])
                                         for k, c in enumerate(ORDER)])}
    folder = game(os.path.join(base, "separate"), files)
    found = texts(folder)
    check("an object for each language: only the English one, with its single words (%d)" % len(found),
          len(found) == 163 and all(r[0] in found for r in WORDS))
    story = "\n".join(sentences("it", 400) + sentences("en", 400))
    lines = game(os.path.join(base, "document"), {"resources.assets": assets([fake.text_asset("story", story)])})
    check("long documents with all the languages: Italian is there", read(lines).has("it") == "it")


def test_one_language(base):
    folder = game(os.path.join(base, "italian"), {"resources.assets": assets([component(sentences("it", 300))])})
    check("a game only in Italian: that is its own language, not a translation",
          read(folder).has("it") is None and read(folder).source()[0] == "it")
    english = game(os.path.join(base, "english"), {"resources.assets": assets([component(
        sentences("en", 300) + ["%08x-30f2-4ec7-9e8a-ed0b9e048d3f" % n for n in range(400)])])})
    check("a game only in English, with many codes: no other language (%s)" % dict(read(english).sentences()),
          set(read(english).sentences()) == {"en"} and read(english).has("it") is None)
    service = game(os.path.join(base, "service"), {"resources.assets": assets(
        [component(sentences("en", 500))] + [component(sentences(c, 70)) for c in ORDER[1:]])})
    check("an online service in many languages (70 sentences each): the game is still to translate",
          read(service).has("it") is None and read(service).source()[0] == "en")
    empty = game(os.path.join(base, "empty"), {}, code=["Start the game now", "Do you want to save it?"])
    check("a game with almost no sentences: the language comes from its code", read(empty).source()[0] == "en")


def test_translated(base):
    """A file already translated by PatchSmith: its original is read."""
    folder = game(os.path.join(base, "translated"), {"resources.assets": assets([component(sentences("en", 300))])})
    path = os.path.join(folder, "Game_Data", "resources.assets")
    os.replace(path, path + project.BACKUP_SUFFIX)
    with open(path, "wb") as f:
        f.write(assets([component(sentences("en", 100) + sentences("it", 200))]))
    project.save_info(path, {"original_hash": project._hash_file(path + project.BACKUP_SUFFIX),
                             "written_hashes": [project._hash_file(path)]})
    unity_texts.forget()
    found = read(folder)
    check("a file translated by PatchSmith is read from its original (%s)" % dict(found.sentences()),
          dict(found.sentences()) == {"en": 300} and found.has("it") is None)


def test_detection(base):
    """The games Steam doesn't know: the sentences say whether the language is already there."""
    rows = [SENTENCES[c] % n for n in range(200) for c in ORDER]
    folder = game(os.path.join(base, "found"), {"resources.assets": assets([component(rows)])})
    found = official_language.detect(folder, "it", "Unity", silent)
    check("not from Steam, Italian among its texts: it already has it (%s)" % found["sources"],
          found["present"] is True and found["language"] == "it")
    check("the final window says to choose it in the game",
          any("Italian" in x for x in official_language.message(found, "it")))
    check("Portuguese is not there", not official_language.detect(folder, "pt", "Unity", silent)["present"])
    reads, original = [], adapter_unity.language_in_texts
    adapter_unity.language_in_texts = lambda *a, **k: reads.append(a) or original(*a, **k)
    installed, about = steam.game_installed, steam.app_info
    steam.game_installed = lambda *_a, **_k: {"appid": "7", "name": "Found", "manifest": "", "folder": folder,
                                              "language": "english"}
    steam.app_info = lambda *_a, **_k: {"common": {"supported_languages": {"english": {"supported": "true"}}}}
    try:
        result = official_language.detect(folder, "it", "Unity", silent)
    finally:
        steam.game_installed, steam.app_info = installed, about
        adapter_unity.language_in_texts = original
    check("Steam says Italian is not there: it is believed, and the files are not read (%s)" % len(reads),
          not reads and not result["present"])
    tables = {"StreamingAssets/aa/StandaloneWindows64/localization-string-tables-%s_assets_all.bundle" % name:
              fake.table_bundles([("Texts_" + code, code, [SENTENCES[code] % 1])])
              for name, code in (("english", "en"), ("french", "fr"))}
    listed = game(os.path.join(base, "listed"), dict(tables, **{"resources.assets": assets([component(rows)])}))
    adapter_unity.language_in_texts = lambda *a, **k: reads.append(a) or original(*a, **k)
    try:
        result = official_language.detect(listed, "it", "Unity", silent)
    finally:
        adapter_unity.language_in_texts = original
    check("a game that lists its languages, without Italian: believed, without reading its files (%d)" % len(reads),
          not reads and not result["present"])
    path, outcome = automatic.prepare(folder, "auto", "it", "fake", silent)
    check("Analyze and translate stops there: nothing is installed", path is None
          and outcome["outcome"].code == "OFFICIAL" and not os.path.exists(os.path.join(folder, "BepInEx")))


def test_flow(base):
    """The files are read once, and not at all by Reapply."""
    reads, real = [], unity_texts.Game

    class Counted(real):
        def __init__(self, *a, **k):
            reads.append(1)
            super().__init__(*a, **k)
    unity_texts.Game = Counted
    folder = game(os.path.join(base, "flow"), {"resources.assets": assets([component(sentences("en", 80))])})
    try:
        path, done, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", silent)
        check("Analyze and translate: the game's files are read once, then freed (%d, %s)" % (
            len(reads), outcome["outcome"].code), done and len(reads) == 1 and not unity_texts._last)
        del reads[:]
        lines = []
        automatic.reapply(folder, lines.append)
        check("Reapply: they are not read again (%d)" % len(reads), not reads)
        ini = adapter_unity.read_ini(os.path.join(folder, *adapter_unity.CONFIG_XUNITY.split("/")))
        check("the language stays the one recognized", ini["General"]["FromLanguage"] == "en")
        automatic.restore(folder, silent)
        automatic.reapply(folder, silent)
        check("Reapply after Restore: they are read again (the language isn't in the game any more), then freed (%d)"
              % len(reads), len(reads) == 1 and not unity_texts._last)
    finally:
        unity_texts.Game = real
    first = read(folder)
    check("the same game is kept in memory", read(folder) is first)
    with open(os.path.join(folder, "Game_Data", "resources.assets"), "ab") as f:
        f.write(b"\x00")
    second = read(folder)
    with open(os.path.join(folder, "Game_Data", "Managed", "Assembly-CSharp.dll"), "ab") as f:
        f.write(b"\x00")
    check("a changed file, or changed code: it is read again", second is not first and read(folder) is not second)


def test_sentences():
    expected = {"I don’t even know what to say...": "en", "Ta <color=#9F253D>Salle</color> est pleine de choses": "fr",
                "ヒップホップアーティストのような": "ja", "这是对时间的说明": "zh-CN", "這是對時間的說明": "zh-TW",
                "Витягує карту з їхньої руки": "uk", "Мы были там, это он": "ru", "무슨 작업이요? 지금": "ko",
                "最終決戦開始時刻": None, "全国大会出場記録": None, "時空の支配者です": "ja",
                "Settings": None, "c05a7ada-30f2-4ec7-9e8a-ed0b9e048d3f": None, "I_W6_Iconic_2D_UD_01_Spawner": None,
                "¡Quiero verlo en acción!": None, "": None, "123 456 789": None}
    wrong = {t: language.of_sentence(t) for t, code in expected.items() if language.of_sentence(t) not in (code,)}
    check("the language of a sentence, None if in doubt (%s)" % wrong, not wrong)
    for code in ORDER:
        check("the sentence of the tests in %s" % code, language.of_sentence(SENTENCES[code] % 7) == code)


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(base, "profiles")
    os.makedirs(automatic.PROFILES_FOLDER)
    adapter_unity.is_running = lambda *_: False
    steam.steam_folder = lambda: None
    test_unity.prepare_components(os.path.join(base, "components"))
    test_sentences()
    for test in (test_objects, test_mixed, test_identifiers, test_japanese, test_limits, test_separate,
                 test_one_language, test_translated, test_detection, test_flow):
        print("--", test.__name__)
        test(os.path.join(base, test.__name__))
    done = sum(1 for _, ok in CHECKS if ok)
    print("\nRESULT: %d/%d checks passed" % (done, len(CHECKS)))
    return 0 if done == len(CHECKS) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
