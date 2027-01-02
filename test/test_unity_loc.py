"""Tests of the Unity Localization adapter (text tables inside the AssetBundles).

Usage: python -I test/test_unity_loc.py <empty_temp_folder> [<bundle with the string tables>]
Always, with fake bundles and games (test/fake_unity.py, no files from real games):
- reading of the bundles (uncompressed, LZ4, LZMA, also in pieces) and of the text tables; the asset tables
  (references, not texts) are not translated;
- a bundle's language from its name ("english(en)"), from its contents ("english", "localization_en",
  "chinese(simplified)") or from the language name if the bundle cannot be read; the official language found this
  way (official_language);
- IL2CPP game with a catalog that checks the fingerprint (CRC): only the translated bundle's one is removed, with
  backup; "Restore originals" puts back catalog and bundle identical; the after-play check sees the catalog put back
  by the game;
- the game's own text tables (JSON TextAssets, adapter_unity_assets), loose or in data.unity3d: a field, a block or a
  file for each language; what is not a table of languages is left alone;
- binary catalog (catalog.bin), CRC that cannot be found, anti-cheat, tables without the source language, Italian
  already in the game: no file changed and a clear reason.
With a real bundle (e.g. a game's English one, which is only read and copied): identical rewrite, texts changed and
read back, full flow with the test translator on a minimal copy of the game and identical restore.
"""
import hashlib
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from patchsmith import (adapter_unity, adapter_unity_assets, adapter_unity_loc,  # noqa: E402
                        auto as automatic, checks, detection, interruption, menu_words, official_language,
                        project)
from patchsmith import backend as backend_module, outcome as outcome_module, unityfs  # noqa: E402
import fake_unity as fake  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def fingerprint(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


EN = ["New Game", "Continue", "Options", "The door is locked. Find the key first.", "Quit to desktop"]
EN2 = ["Talk to the blacksmith", "You found a rusty sword!"]
FR = ["Nouvelle partie", "Continuer", "Options", "La porte est fermée.", "Quitter"]
IT = ["Nuova partita", "Continua", "Opzioni", "La porta è chiusa.", "Esci"]
GUID = ["0123456789abcdef0123456789abcdef", "fedcba9876543210fedcba9876543210"]


def table(name, code, texts, **options):
    return fake.table_bundles([(name, code, texts)], **options)


def test_format(base):
    check("LZ4: literals and repeats (overlapping too)",
              unityfs.lz4_decompress(b"\x50hello", 5) == b"hello"
              and unityfs.lz4_decompress(b"\x32abc\x03\x00", 9) == b"abcabcabc"
              and unityfs.lz4_decompress(b"\x15a\x01\x00", 10) == b"a" * 10)
    inner = fake.tables_file([("UI_en", "en", EN), ("Asset_en", "en", GUID)])
    resources = b"\x05\x00\x00\x00Ciao!" * 300
    all_ = True
    for compression in (None, "lz4", "lzma"):
        byte = fake.bundle([("CAB-1", inner), ("CAB-1.resS", resources)], compression=compression, block=700)
        b = unityfs.Bundle(byte)
        texts = [t for _, t in adapter_unity_loc.TablesFile(byte).texts()]
        path = os.path.join(base, "format-%s.bundle" % compression)
        with open(path, "wb") as f:
            f.write(byte)
        old = unityfs._LZMA_PIECE
        unityfs._LZMA_PIECE = 500  # also LZMA in pieces (in games: blocks of more than 16 MB)
        try:
            with unityfs.Index(path) as idx:
                pieces = {n: b"".join(p for _, p in idx.pieces(s, s + d)) for n, s, d, _ in idx.nodes}
        finally:
            unityfs._LZMA_PIECE = old
        all_ = all_ and b.file["CAB-1"] == inner and texts == EN and pieces == {"CAB-1": inner,
                                                                                  "CAB-1.resS": resources}
    check("uncompressed, LZ4 and LZMA (in blocks) bundles: inner files and tables read, also in pieces; the "
              "asset table (references) is not among the texts", all_)
    broken = os.path.join(base, "broken.bundle")
    with open(broken, "wb") as f:
        f.write(fake.bundle([("CAB-1", inner)], compression="lz4", block=700)[:-50])  # truncated
    try:
        with unityfs.Index(broken) as idx:
            for _ in idx.pieces():
                pass
        error = None
    except ValueError as e:
        error = e
    check("truncated bundle: format error (ValueError), not a crash", isinstance(error, ValueError))
    # uncompressed and in a single block (like the large bundles of SWORN or LumenTale): read in pieces, only the part
    # that is needed
    big = os.path.join(base, "one-block.bundle")
    with open(big, "wb") as f:
        f.write(fake.bundle([("CAB-1", inner), ("CAB-1.resS", resources)], block=1 << 30))
    old = unityfs._LZMA_PIECE
    unityfs._LZMA_PIECE = 500
    try:
        with unityfs.Index(big) as idx:
            blocks = len(idx.blocks)
            _, s, d, _ = idx.nodes[1]
            pieces = list(idx.pieces(s + 10, s + 1700))
    finally:
        unityfs._LZMA_PIECE = old
    check("uncompressed bundle in a single block: read in small pieces, only the requested part",
              blocks == 1 and len(pieces) == 4 and all(len(p) <= 500 for _, p in pieces)
              and pieces[0][0] == s + 10 and b"".join(p for _, p in pieces) == resources[10:1700])
    # LZMA in pieces with a stream that ends before the size written in the index: no EOFError
    short = bytearray(fake.bundle([("CAB-1", inner)], compression="lzma", block=1 << 20))
    q = short.index(b"\x00" * 16 + b"\x00\x00\x00\x01") + 20  # first block entry: decompressed size
    short[q:q + 4] = (int.from_bytes(short[q:q + 4], "big") + 300).to_bytes(4, "big")
    path = os.path.join(base, "lzma-short.bundle")
    with open(path, "wb") as f:
        f.write(bytes(short))
    unityfs._LZMA_PIECE = 500
    try:
        with unityfs.Index(path) as idx:
            was_read = b"".join(p for _, p in idx.pieces())
        error = None
    except Exception as e:  # noqa: BLE001 - any error that is not a format error is the defect being looked for
        was_read, error = b"", e
    finally:
        unityfs._LZMA_PIECE = old
    check("LZMA in pieces shorter than expected: what is there is read, no EOFError",
              (error is None and was_read == inner) or isinstance(error, ValueError))
    f = adapter_unity_loc.TablesFile(fake.table_bundles([("UI_en", "en", EN)]))
    reread_texts = [t for _, t in adapter_unity_loc.TablesFile(f.serialize(
        {pos: "IT %d àèìòù" % k for k, (pos, _) in enumerate(f.texts())})).texts()]
    check("table rewritten (different lengths, accents): read back equal and in the same order",
              reread_texts == ["IT %d àèìòù" % k for k in range(len(EN))])


def test_languages(base):
    # names like LumenTale: the language in full, without a code; the Locales and the shared data are not languages
    a = os.path.join(base, "lumentale-names")
    os.makedirs(a)
    for name, byte in {
        "localization-string-tables-english_assets_all.bundle": table("UI_en", "en", EN, compression="lz4"),
        "localization-string-tables-italiano_assets_all.bundle": table("UI_it", "it", IT),
        "localization-string-tables-français_assets_all.bundle": table("UI_fr", "fr", FR),
        "localization-locales_assets_all.bundle": fake.bundle([("CAB-loc", b"\x00" * 64)]),
        "localization-assets-shared_assets_all.bundle": table("Images", "en", GUID),
    }.items():
        with open(os.path.join(a, name), "wb") as f:
            f.write(byte)
    check("language from the contents (m_LocaleId): 'english', 'italiano', 'français' without a code in the name; "
              "Locales and asset tables ignored",
              adapter_unity_loc.tables_by_content(a) == {
                  "en": "localization-string-tables-english_assets_all.bundle",
                  "it": "localization-string-tables-italiano_assets_all.bundle",
                  "fr": "localization-string-tables-français_assets_all.bundle"})
    # names like Lego Party and Rogue Blight; for an unreadable bundle the language name counts
    b = os.path.join(base, "various-names")
    os.makedirs(b)
    for name, byte in {
        "localization_en_assets_all.bundle": table("config_ui_en", "en", EN),
        "localization-string-tables-chinese(simplified)_assets_all.bundle": table("UI_zh", "zh-CN", ["开始游戏"]),
        "localization-string-tables-deutsch_assets_all.bundle": b"non e' un bundle",
        "localization-asset-tables-english(en)_assets_all.bundle": table("Asset_en", "en", EN),
        "localization-string-tables-polish(pl)_assets_all.bundle": b"rovinato, ma il codice e' nel nome",
    }.items():
        with open(os.path.join(b, name), "wb") as f:
            f.write(byte)
    check("language: 'localization_en', 'chinese(simplified)' from the contents (zh-CN), '(pl)' from the name, "
              "unreadable 'deutsch' from the language name; asset tables excluded",
              sorted(adapter_unity_loc.tables_by_content(b)) == ["de", "en", "pl", "zh-cn"]
              and adapter_unity_loc.tables(b)["en"] == "localization_en_assets_all.bundle")
    # official language: the catalog does not list the Locales, the tables say Italian is there
    game = os.path.join(base, "official-from-content")
    fake.il2cpp_game(game, {"localization-string-tables-english_assets_all.bundle": table("UI_en", "en", EN),
                               "localization-string-tables-italiano_assets_all.bundle": table("UI_it", "it", IT)},
                       ("catalog.json", fake.catalog([])))
    languages, data = official_language.languages_in_files(game, "Unity", "it")
    check("official language: Italian found from the tables (the catalog does not say it)",
              data.get("found") is True and {"en", "it"} <= {c.lower() for c in languages})
    # "Translate anyway": the English table is translated, the official Italian one stays as it is
    bundles = [os.path.join(d, n) for d, _, names in os.walk(game) for n in names if n.endswith(".bundle")]
    before = {b: fingerprint(b) for b in bundles}
    path, _, d = automatic.analyze_and_translate(game, "en", "it", backend="fake", log=silent)
    first = d["outcome"].code
    path2, completed, d = automatic.analyze_and_translate(game, "en", "it", backend="fake", log=silent,
                                                          translate_anyway=True)
    changed = [os.path.basename(b) for b in bundles if fingerprint(b) != before[b]]
    check("official language and 'Translate anyway': only the English table changes, and 'Restore originals' puts it "
          "back (%s)" % changed, not path and first == "OFFICIAL" and path2 and completed
          and changed == ["localization-string-tables-english_assets_all.bundle"]
          and automatic.restore(game, silent) and before == {b: fingerprint(b) for b in bundles})


def test_one_bundle(base):
    """The tables of several languages in the same bundle: only those of the original language are translated."""
    name = "localization-string-tables_assets_all.bundle"
    texts = {"en": EN, "fr": FR, "de": ["Neues Spiel", "Weiter", "Optionen", "Die Tür ist zu.", "Beenden"], "it": IT}

    def tables_of(bundle_folder):
        byte = read_file(os.path.join(bundle_folder, name))
        return {c: [t for _, t in adapter_unity_loc.TablesFile(byte, c).texts()] for c in texts}

    def several(codes):
        return {name: fake.table_bundles([("UI_" + c, c, texts[c]) for c in codes], compression="lz4")}

    translated = dict(texts, en=["[it] " + t for t in EN], it=[])
    for codes in (("de", "fr", "en"), ("en", "fr", "de")):
        game, folder, path, outcome, before = _flow(base, "-".join(codes), several(codes), None, origin="auto")
        e = outcome["outcome"]
        check("one bundle, %s: only the English table is translated (%s, %d texts)" % (
            ", ".join(codes), e.code, e.translated_items),
            e.code == "OK" and e.translated_items == len(EN) and tables_of(folder) == translated)
    check("one bundle: it is listed under each of its languages",
          {c: [os.path.basename(p) for p in ps] for c, ps in adapter_unity_loc.table_bundles(game).items()}
          == {c: [name] for c in codes})
    check("one bundle: the profile says the language",
          [f.get("language") for f in automatic._read_profile(path)["file"]] == ["en"])
    check("one bundle: for the pre-translation too, only the original English texts",
          [t for t in adapter_unity.extract_texts(game, adapter_unity.analyze(game), "en", silent)
           if t in sum(texts.values(), []) or t.startswith("[it]")] == EN)

    # translated by 0.17.0, which took all the tables for English: its profile goes on working, and a new "Analyze
    # and translate" puts the other languages back and keeps the corrections
    profile = automatic._read_profile(path)
    del profile["file"][0]["language"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f)
    p = project.Project(path, silent, test=True)
    p.translate(backend_module.create_backend("fake", silent))
    old = tables_of(folder)
    p.memory[EN[0]] = "Partita nuova"  # (corrected by hand)
    p._save_memory()
    automatic.reapply(game, silent, test=True)
    again = tables_of(folder)
    check("one bundle, profile of 0.17.0: 'Reapply' writes what it wrote then, with the correction",
          old == dict({c: ["[it] " + t for t in ts] for c, ts in texts.items()}, it=[])
          and again == dict(old, en=["Partita nuova"] + translated["en"][1:]))
    _path, _full, outcome = automatic.analyze_and_translate(game, "auto", "it", backend="fake", log=silent)
    check("one bundle, translated by 0.17.0: the other languages are back, the correction stays",
          outcome["outcome"].code == "OK" and tables_of(folder) == dict(
              translated, en=["Partita nuova"] + translated["en"][1:]))
    automatic.restore(game, silent)
    check("one bundle: restored identical", _unchanged(folder, before))

    _game, folder, _path, outcome, before = _flow(base, "official", several(("en", "de", "it")), None)
    check("one bundle with Italian too, not as the first: the game already has it", outcome["outcome"].code ==
          "OFFICIAL" and _unchanged(folder, before))
    _game, folder, _path, outcome, before = _flow(base, "from-french", several(("en", "de", "fr")), None, origin="fr")
    check("one bundle, from French: only the French table", tables_of(folder) == dict(
        texts, fr=["[it] " + t for t in FR], it=[]))
    # the code in the name of a bundle with one language is not always the one written in its tables
    data = os.path.join(base, "name")
    os.makedirs(data)
    with open(os.path.join(data, "localization-string-tables-english(en)_assets_all.bundle"), "wb") as f:
        f.write(table("UI_en", "en-US", EN))
    bundles = adapter_unity_loc.table_bundles(data)
    check("a bundle with one language: no language to choose inside it", bundles == {
        "en": ["localization-string-tables-english(en)_assets_all.bundle"]}
        and adapter_unity_loc.bundles_of(bundles, "en") == [(bundles["en"][0], None)])


def test_renamed_bundle(base):
    """An update gives the bundles another name (the hash in it): the one translated is no longer there."""
    name = "localization-string-tables-english(en)_assets_all_%s.bundle"
    game, folder, _path, outcome, _ = _flow(base, "renamed", {name % "0a1b": table("UI_en", "en", EN)}, None)
    os.remove(os.path.join(folder, name % "0a1b"))
    with open(os.path.join(folder, name % "2c3d"), "wb") as f:
        f.write(table("UI_en", "en", EN))
    restored = {}
    check("renamed bundle: 'Restore originals' removes the old copy, and doesn't say that the game is elsewhere",
          outcome["outcome"].code == "OK" and automatic.restore(game, silent, restored)
          and restored["outcome"].code == "OK" and os.listdir(folder) == [name % "2c3d"])
    # damaged, or in a format of a new version: nothing to recognize, but no error either
    data, failed = table("UI_en", "en", EN), []
    path = os.path.join(folder, name % "0a1b")  # (the one in the game profile)
    for n in range(0, len(data), max(1, len(data) // 40)):
        with open(path, "wb") as f:
            f.write(data[:n])
        try:
            automatic.restore(game, silent, restored)
        except Exception as e:  # noqa: BLE001
            failed.append("%d: %s" % (n, type(e).__name__))
    check("damaged bundle: 'Restore originals' has nothing to restore (%s)" % ", ".join(failed[:3]), not failed
          and restored["outcome"].code == "ALREADY_ORIGINAL")


def _flow(base, name, bundle_aa, catalog, extra=None, origin="en"):
    """Analyze and translate (test translator) on a fake IL2CPP game: (game, bundle_folder, profile, outcome,
    fingerprints before)."""
    game = os.path.join(base, name)
    bundle_folder = fake.il2cpp_game(game, bundle_aa, catalog, extra)
    before = {n: fingerprint(os.path.join(bundle_folder, n)) for n in bundle_aa}
    if catalog:
        before[catalog[0]] = fingerprint(os.path.join(os.path.dirname(bundle_folder), catalog[0]))
    profile, _full, outcome = automatic.analyze_and_translate(game, origin, "it", backend="fake", log=silent)
    return game, bundle_folder, profile, outcome, before


def _unchanged(bundle_folder, before):
    aa = os.path.dirname(bundle_folder)
    return all(fingerprint(os.path.join(bundle_folder if n.endswith(".bundle") else aa, n)) == h
               for n, h in before.items()) and not any("patchsmith" in n for d in (aa, bundle_folder)
                                                      for n in os.listdir(d))


def test_crc(base):
    en = "localization-string-tables-english(en)_assets_all.bundle"
    fr = "localization-string-tables-french(fr)_assets_all.bundle"
    catalog = fake.catalog([(en, 3530401984), (fr, 167159835)])
    game, bundle_folder, profile, outcome, before = _flow(
        base, "crc", {en: table("UI_en", "en", EN, compression="lz4"), fr: table("UI_fr", "fr", FR)},
        ("catalog.json", catalog))
    catalog_path = os.path.join(os.path.dirname(bundle_folder), "catalog.json")
    entries = json.load(open(profile, encoding="utf-8"))["file"] if profile else []
    check("CRC checked: profile with the catalog to fix for the English bundle",
              entries == [{"path": "Game_Data/StreamingAssets/aa/StandaloneWindows64/" + en,
                        "format": "unity-tables", "catalog": "Game_Data/StreamingAssets/aa/catalog.json"}])
    translated_items = [t for _, t in adapter_unity_loc.TablesFile(os.path.join(bundle_folder, en)).texts()]
    after = read_file(catalog_path)
    check("CRC: English bundle translated; in the catalog CRC 0 only for it (the French one stays), same length",
              translated_items == ["[it] " + t for t in EN] and fake.catalog_crc(after) == {en: 0, fr: 167159835}
              and len(after) == len(catalog) and fingerprint(os.path.join(bundle_folder, fr)) == before[fr])
    check("CRC: backup of the original catalog and its info (like the other files)",
              read_file(catalog_path + project.BACKUP_SUFFIX) == catalog
              and project.read_info(catalog_path) is not None)
    reapply_outcome = {}
    check("CRC: Reapply does the same again (catalog and bundle as before)",
              automatic.reapply(game, silent, test=True, outcome=reapply_outcome)
              and read_file(catalog_path) == after and fake.catalog_crc(after)[en] == 0)
    # a new "Analyze and translate": in the game the catalog already has CRC 0 (written by PatchSmith), but the game
    # profile's entry must keep naming it (the original in the backup counts)
    profile2, _full, outcome2 = automatic.analyze_and_translate(game, "en", "it", backend="fake", log=silent)
    check("CRC: a new 'Analyze and translate' keeps the catalog in the profile (the original counts, not the CRC "
              "already 0)",
              profile2 == profile and outcome2["outcome"].code == "OK"
              and json.load(open(profile, encoding="utf-8"))["file"] == entries and read_file(catalog_path) == after)
    # the game puts back its files (Steam's file verification): the after-play check sees it
    shutil.copyfile(catalog_path + project.BACKUP_SUFFIX, catalog_path)
    shutil.copyfile(os.path.join(bundle_folder, en + project.BACKUP_SUFFIX), os.path.join(bundle_folder, en))
    c = checks._Context(profile, json.load(open(profile, encoding="utf-8")), {}, silent, False, None)
    problems = checks._verify_file(c)
    check("CRC: catalog put back by the game -> the after-play check puts it back (Reapply)",
              any(p.code == "RESTORED_BY_GAME" and "catalog.json" in p.message for p in problems))
    automatic.reapply(game, silent, test=True)
    check("CRC: after Reapply the bundle is translated again and the CRC is 0 again in the catalog",
              [t for _, t in adapter_unity_loc.TablesFile(os.path.join(bundle_folder, en)).texts()]
              == ["[it] " + t for t in EN] and read_file(catalog_path) == after)
    check("CRC: Restore originals puts back identical catalog and bundle, no PatchSmith file",
              automatic.restore(game, silent) and _unchanged(bundle_folder, before))

    # two bundles for the source language (tables packed separately), both with the CRC
    en2 = "localization-string-tables-english(en)_assets_dialogues.bundle"
    catalog = fake.catalog([(en, 11), (en2, 22), (fr, 33)])
    game, bundle_folder, profile, outcome, before = _flow(
        base, "crc-two", {en: table("UI_en", "en", EN), en2: table("Dialogues_en", "en", EN2, compression="lzma"),
                          fr: table("UI_fr", "fr", FR)}, ("catalog.json", catalog))
    after = read_file(os.path.join(os.path.dirname(bundle_folder), "catalog.json"))
    check("CRC with two English bundles: both translated, CRC 0 for both, the French one stays",
              [t for _, t in adapter_unity_loc.TablesFile(os.path.join(bundle_folder, en2)).texts()]
              == ["[it] " + t for t in EN2] and fake.catalog_crc(after) == {en: 0, en2: 0, fr: 33})
    check("CRC with two bundles: Restore puts everything back identical",
              automatic.restore(game, silent) and _unchanged(bundle_folder, before))

    # a game update changes only the catalog (not the English table): the new catalog has the CRC again and the game
    # would not load the translated table. The after-play check fixes it by itself (Reapply).
    catalog = fake.catalog([(en, 3530401984), (fr, 167159835)])
    game, bundle_folder, profile, outcome, before = _flow(
        base, "crc-updated", {en: table("UI_en", "en", EN), fr: table("UI_fr", "fr", FR)},
        ("catalog.json", catalog))
    catalog_path = os.path.join(os.path.dirname(bundle_folder), "catalog.json")
    updated = fake.catalog([(en, 3530401984), (fr, 4242), ("new_assets_all.bundle", 77)])
    with open(catalog_path, "wb") as f:
        f.write(updated)
    c = checks._Context(profile, json.load(open(profile, encoding="utf-8")), {}, silent, False, None)
    problems = checks._verify_file(c)
    check("CRC: update that changes only the catalog -> automatic fix (Reapply), not 'Analyze and "
              "translate'",
              [p.code for p in problems] == ["RESTORED_BY_GAME"] and problems[0].safe
              and problems[0].key == "reapply" and "catalog.json" in problems[0].message)
    automatic.reapply(game, silent, test=True)
    after = read_file(catalog_path)
    check("CRC: after the update the new catalog has CRC 0 for the translated bundle (the rest as in the "
              "update) and becomes the original",
              fake.catalog_crc(after) == {en: 0, fr: 4242, "new_assets_all.bundle": 77}
              and read_file(catalog_path + project.BACKUP_SUFFIX) == updated
              and [t for _, t in adapter_unity_loc.TablesFile(os.path.join(bundle_folder, en)).texts()]
              == ["[it] " + t for t in EN])
    check("CRC: after the update Restore puts back the updated catalog and the original bundle",
              automatic.restore(game, silent) and read_file(catalog_path) == updated
              and fingerprint(os.path.join(bundle_folder, en)) == before[en]
              and not [n for d in (bundle_folder, os.path.dirname(bundle_folder)) for n in os.listdir(d)
                       if "patchsmith" in n])

    # catalog without CRC (like SWORN): the catalog is not touched
    game, bundle_folder, profile, outcome, before = _flow(
        base, "crc-zero", {en: table("UI_en", "en", EN)}, ("catalog.json", fake.catalog([(en, 0)])))
    check("CRC 0 (like SWORN): bundle translated, catalog untouched and without backup",
              outcome["outcome"].code == "OK" and fingerprint(os.path.join(os.path.dirname(bundle_folder),
                                                                      "catalog.json")) == before["catalog.json"]
              and not os.path.exists(os.path.join(os.path.dirname(bundle_folder), "catalog.json"
                                                  + project.BACKUP_SUFFIX))
              and "catalog" not in json.load(open(profile, encoding="utf-8"))["file"][0])


def test_refusals(base):
    en = "localization-string-tables-english(en)_assets_all.bundle"
    # binary catalog (Addressables 2, Unity 6): it is not known whether it checks the fingerprint
    game, bundle_folder, profile, outcome, before = _flow(
        base, "catalog-bin", {en: table("UI_en", "en", EN)}, ("catalog.bin", b"\x01\x02catalogo binario"))
    e = outcome["outcome"]
    check("catalog.bin: not supported, with the binary catalog as the reason, no file modified",
              profile is None and e.code == "NOT_SUPPORTED" and "catalog.bin" in e.reason
              and "BepInEx" not in e.reason and _unchanged(bundle_folder, before))
    # the catalog checks the fingerprint of other bundles and does not name this one: it cannot be removed
    game, bundle_folder, profile, outcome, before = _flow(
        base, "crc-unknown", {en: table("UI_en", "en", EN)},
        ("catalog.json", fake.catalog([("other.bundle", 777)])))
    e = outcome["outcome"]
    check("CRC not found in the catalog: not supported (fingerprint), no file modified",
              profile is None and e.code == "NOT_SUPPORTED" and "CRC" in e.reason
              and _unchanged(bundle_folder, before))
    # anti-cheat: before looking at the tables, also in IL2CPP games
    game, bundle_folder, profile, outcome, before = _flow(
        base, "anticheat", {en: table("UI_en", "en", EN)}, ("catalog.json", fake.catalog([(en, 0)])),
        extra={"EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe": b"fake"})
    check("anti-cheat (IL2CPP with tables): detected, ANTICHEAT, no bundle written",
              any(r["section"] == "AntiCheat" for r in detection.detect(game)["results"])
              and profile is None and outcome["outcome"].code == "ANTICHEAT" and _unchanged(bundle_folder, before))
    # tables, but not in the source language: the reason says so (not "requires BepInEx 6")
    game, bundle_folder, profile, outcome, before = _flow(
        base, "no-source-table", {"localization-string-tables-french(fr)_assets_all.bundle": table("UI_fr", "fr", FR)},
        ("catalog.json", fake.catalog([])))
    e = outcome["outcome"]
    check("tables without the source language: clear reason with the game's languages (by name) and what to "
              "choose, no file modified",
              profile is None and e.code == "NOT_SUPPORTED" and "text tables" in e.reason
              and "original language" in e.reason and "French (fr)" in e.reason and '"From:"' in e.reason
              and "IL2CPP" not in e.reason and "BepInEx" not in e.reason and _unchanged(bundle_folder, before))
    # with the language the game has as source language chosen: its table is translated
    game, bundle_folder, profile, outcome, before = _flow(
        base, "french-source",
        {"localization-string-tables-french(fr)_assets_all.bundle": table("UI_fr", "fr", FR)},
        ("catalog.json", fake.catalog([])), origin="fr")
    check("tables without English, French chosen as source: the French table is translated",
              outcome["outcome"].code == "OK" and [t for _, t in adapter_unity_loc.TablesFile(os.path.join(
                  bundle_folder, "localization-string-tables-french(fr)_assets_all.bundle")).texts()]
              == ["[it] " + t for t in FR])
    # Italian already in the game, with Lego Party-style names: official language
    game, bundle_folder, profile, outcome, before = _flow(
        base, "italian-inside", {"localization_en_assets_all.bundle": table("ui_en", "en", EN),
                                  "localization_it_assets_all.bundle": table("ui_it", "it", IT)},
        ("catalog.json", fake.catalog([])))
    check("Italian already in the game ('localization_it' names): OFFICIAL, no file modified",
              profile is None and outcome["outcome"].code == "OFFICIAL" and _unchanged(bundle_folder, before))
    # names without a code: the English table is found from the contents and translated (before: "not supported")
    game, bundle_folder, profile, outcome, before = _flow(
        base, "names-without-code", {"localization-string-tables-english_assets_all.bundle":
                                    table("UI_en", "en", EN, compression="lz4")},
        ("catalog.json", fake.catalog([("localization-string-tables-english_assets_all.bundle", 0)])))
    translated_items = [t for _, t in adapter_unity_loc.TablesFile(os.path.join(
        bundle_folder, "localization-string-tables-english_assets_all.bundle")).texts()]
    check("English table without a code in the name: found from the contents and translated",
              outcome["outcome"].code == "OK" and translated_items == ["[it] " + t for t in EN])


def test_real_bundle(base, bundle):
    data = open(bundle, "rb").read()
    f = adapter_unity_loc.TablesFile(data)
    texts = f.texts()
    b = unityfs.Bundle(data)
    name = b.nodes[0][0]
    s = unityfs.SerializedFile(b.file[name])
    check("bundle read: %d texts; inner file rewritten without changes is identical byte for byte" % len(texts),
              texts and s.with_new_texts({}) == b.file[name])
    new_items = {pos: "IT %d àèìòù" % k for k, (pos, _) in enumerate(texts)}
    reread_texts = adapter_unity_loc.TablesFile(f.serialize(new_items)).texts()
    check("texts changed (different lengths, accents): read back equal and in the same order",
              [t for _, t in reread_texts] == ["IT %d àèìòù" % k for k in range(len(texts))])
    # full flow on a minimal copy of the game: only the bundle and the catalog, under *_Data
    game = os.path.join(base, "Game")
    bundle_folder = os.path.join(game, "Game_Data", "StreamingAssets", "aa", "StandaloneWindows64")
    os.makedirs(bundle_folder)
    copy_dir = os.path.join(bundle_folder, os.path.basename(bundle))
    shutil.copyfile(bundle, copy_dir)
    catalog = os.path.join(os.path.dirname(os.path.dirname(bundle)), "catalog.json")
    if os.path.exists(catalog):
        shutil.copyfile(catalog, os.path.join(os.path.dirname(bundle_folder), "catalog.json"))
    before = hashlib.sha256(open(copy_dir, "rb").read()).hexdigest()
    path = automatic._prepare_unity_tables(game, None, "en", "it", silent)
    p = project.Project(path, silent, test=True)
    p.memory = {t: "[it] " + t for _, t in texts}
    p._save_memory = lambda: None
    p.apply()
    translated_items = [t for _, t in adapter_unity_loc.TablesFile(copy_dir).texts()]
    check("flow: English table translated in the bundle, with backup",
              translated_items == ["[it] " + t for _, t in texts] and os.path.exists(copy_dir + project.BACKUP_SUFFIX))
    check("restore: bundle identical to the original, no PatchSmith file left",
              automatic.restore(game, silent) and hashlib.sha256(open(copy_dir, "rb").read()).hexdigest()
              == before and not [n for n in os.listdir(bundle_folder) if "patchsmith" in n])


def _bin_catalog(entries, double=None):
    """Fake catalog.bin like the Addressables 2 one (Big Dig): for each bundle the entry name with the fingerprint,
    the Hash128 fingerprint (16 bytes), the bundle's name (a string with its length in front) and the record of 5
    numbers (fingerprint, name, CRC, size, common data). double: name of a bundle with a second record (ambiguous)."""
    import struct
    data = bytearray(b"\x42\x89\xe3\x0d\x02\x00\x00\x00" + b"\x00" * 24)

    def read_string(s):
        data.extend(struct.pack("<I", len(s)))
        start = len(data)
        data.extend(s)
        return start
    for i, (name, crc) in enumerate(entries):
        hex_str = ("%02x" % (i + 1)) * 16
        read_string(("%s_%s.bundle" % (name[:-len(".bundle")], hex_str)).encode())
        read_string(("{UnityEngine.AddressableAssets.Addressables.RuntimePath}\\StandaloneWindows64\\%s"
                     % name).encode())
        h = len(data)
        data.extend(bytes.fromhex(hex_str))
        b = read_string(hex_str.encode())
        for _ in range(2 if name == double else 1):
            data.extend(struct.pack("<5I", h, b, crc, 1234 + i, 0x20))
        data.extend(b"\x00\x01")  # the records are not aligned to 4 bytes
    return bytes(data)


def test_catalog_bin(base):
    """Binary catalog (catalog.bin, Addressables 2): the translated bundle's CRC is zeroed, nothing else."""
    import struct
    english = "localization-string-tables-english(en)_assets_all.bundle"
    french = "localization-string-tables-french(fr)_assets_all.bundle"
    aa = os.path.join(base, "aa")
    os.makedirs(os.path.join(aa, "StandaloneWindows64"))
    for n in (english, french):
        open(os.path.join(aa, "StandaloneWindows64", n), "wb").write(b"UnityFS")
    catalog = os.path.join(aa, "catalog.bin")
    byte = _bin_catalog([(french, 0x11111111), (english, 0xd345c8b3)])
    open(catalog, "wb").write(byte)
    bundle = os.path.join(aa, "StandaloneWindows64", english)
    state = adapter_unity_loc.bundle_crc(bundle)
    new = adapter_unity_loc.remove_crc(byte, [english])
    mismatched = [i for i in range(len(byte)) if byte[i] != new[i]] if new and len(new) == len(byte) else None
    crc_fr = adapter_unity_loc._record_bin(byte, french)
    check("catalog.bin: CRC of the English bundle found ('checked'); only that one removed (4 bytes at 0, the "
              "French one stays)", state[0] == "checked" and mismatched is not None and len(mismatched) == 4
              and new[mismatched[0]:mismatched[0] + 4] == b"\x00" * 4 and crc_fr
              and struct.unpack_from("<I", new, crc_fr[0])[0] == 0x11111111)
    open(catalog, "wb").write(new)
    check("catalog.bin: after the change the bundle is 'unlocked'",
              adapter_unity_loc.bundle_crc(bundle)[0] == "unlocked")
    ambiguous = _bin_catalog([(english, 0xd345c8b3)], double=english)
    open(catalog, "wb").write(ambiguous)
    check("catalog.bin: two records for the same bundle -> 'binary' and no change (nothing is touched)",
              adapter_unity_loc.bundle_crc(bundle)[0] == "binary"
              and adapter_unity_loc.remove_crc(ambiguous, [english]) is None)
    open(catalog, "wb").write(_bin_catalog([(french, 1)]))
    check("catalog.bin that does not name the bundle -> 'binary'", adapter_unity_loc.bundle_crc(bundle)[0] == "binary")


def test_small_tables(base):
    """Tables with only a few of the game's texts (e.g. those of the menu): XUnity is needed for the others."""
    story = [t + "." for t in _lines(400)[0]]
    others = {"Game_Data/resources.assets": fake.serialized_strings(story)}
    readable = dict(others, **{  # (metadata of a version that BepInEx 6 reads: XUnity can start)
        "Game_Data/il2cpp_data/Metadata/global-metadata.dat": struct.pack("<Ii", 0xFAB11BAF, 31)})
    name = "localization-string-tables-%s_assets_all.bundle"
    menu = {name % "english": table("UI_en", "en", EN), name % "german": table("UI_de", "de", EN[::-1])}

    def prepared(folder, extra, bundles=None, catalog=None):
        game = os.path.join(base, folder)
        fake.il2cpp_game(game, bundles or menu, catalog, extra)
        path, outcome = automatic.prepare(game, "auto", "it", "fake", silent)
        code = outcome["outcome"].code if "outcome" in outcome else "ready"
        return automatic._read_profile(path) if path else {}, code

    game, folder, _profile, outcome, before = _flow(base, "small", menu, None, others)
    e = outcome["outcome"]
    check("small tables where XUnity can't start: translated, and the player reads that the rest isn't (%s)" % e.code,
          (e.code, e.engine, e.written, e.reason) == ("PARTIAL", "unity-localization", True, automatic.LEFT_IN_UNITY))
    text = outcome_module.window(e, "translate")["text"]
    check("small tables: the window says that a part is translated and which language to keep",
          text.startswith("Only a part of the game") and "keep the original language selected" in text)
    automatic.restore(game, silent)
    check("small tables: Restore originals", _unchanged(folder, before))

    engine = ["Hidden/Nature/Tree Creator Bark %d" % i for i in range(200)] + [
        "Legacy Shaders/Bumped Specular %d" % i for i in range(200)]
    profile, _code = prepared("engine", {"Game_Data/resources.assets": fake.serialized_strings(engine)})
    check("small tables that have all the texts: the names of the engine's objects are not texts left behind",
          profile.get("engine") == "unity-localization" and "texts_left_in" not in profile)

    profile, _code = prepared("both", readable)
    check("small tables where XUnity can start: the tables and XUnity", profile.get("engine") == "unity" and
          [(f["format"], f["path"].split("/")[-1]) for f in profile["file"]] == [("unity-tables", name % "english")]
          and "texts_left_in" not in profile)
    profile, code = prepared("not-english", readable, {name % "german": menu[name % "german"]})
    check("small tables without the original language: XUnity alone (%s)" % code,
          profile.get("engine") == "unity" and profile["file"] == [])

    # 300 texts or more: they are not the whole game if many sentences are not among them
    whole = {name % "english": table("UI_en", "en", _lines(320)[0])}
    metadata = {k: v for k, v in readable.items() if k not in others}

    def outside(sentences, *more):
        return dict(metadata, **{"Game_Data/resources.assets": fake.serialized_strings(sentences)}, **dict(more))
    for folder, sentences in (("whole", story[:55]), ("whole-same", _lines(320)[0] + story[:200])):
        profile, _code = prepared(folder, outside(sentences), whole)
        check("tables of the whole game, and few sentences outside them (%s): without XUnity, as always" % folder,
              profile.get("engine") == "unity-localization" and "texts_left_in" not in profile)
    profile, _code = prepared("whole-beside", readable, whole)
    check("320 texts in the tables and 400 sentences outside: the tables and XUnity", profile.get("engine") == "unity"
          and [f["format"] for f in profile["file"]] == ["unity-tables"] and "texts_left_in" not in profile)
    def stop(*_):
        raise interruption.Interrupted("stopped")
    real, automatic._many_beside_tables = automatic._many_beside_tables, stop
    game = os.path.join(base, "whole-beside")
    try:
        automatic.prepare(game, "auto", "it", "fake", silent)
        stopped = False
    except interruption.Interrupted:
        stopped = True
    finally:
        automatic._many_beside_tables = real
    check("...analyzed again and stopped halfway: its profile still says that it is translated with XUnity too",
          stopped and automatic._read_profile(automatic.find_profile(game)) == profile)
    profile, _code = prepared("whole-quarter", readable, {name % "english": table("UI_en", "en", _lines(1700)[0])})
    check("1700 texts in the tables and 400 sentences outside, less than a quarter: without XUnity",
          profile.get("engine") == "unity-localization" and "texts_left_in" not in profile)
    for folder, extra in (("whole-old", others), ("whole-mods", dict(readable, **{"winhttp.dll": b"another loader"}))):
        profile, _code = prepared(folder, extra, whole)
        check("320 texts in the tables and 400 outside, where XUnity can't be added (%s): the tables, and it is said"
              % folder, (profile.get("engine"), profile.get("texts_left_in")) == ("unity-localization", "unity"))
    profile, code = prepared("whole-catalog", readable, whole, ("catalog.bin", b"\x01\x02binary catalog"))
    check("320 texts in tables that can't be changed and 400 outside: XUnity alone (%s)" % code,
          profile.get("engine") == "unity" and profile["file"] == [])

    # translated by 0.17.0: the tables are read from their backup, so the sentences outside are the same
    for folder, sentences, engine in (("before-few", _lines(320)[0] + story[:55], "unity-localization"),
                                      ("before-many", story, "unity")):
        real, automatic._many_beside_tables = automatic._many_beside_tables, lambda *_: False
        try:
            game, bundles, _p, outcome, before = _flow(base, folder, whole, None, outside(sentences))
        finally:
            automatic._many_beside_tables = real
        path, _outcome = automatic.prepare(game, "auto", "it", "fake", silent)
        profile = automatic._read_profile(path)
        check("translated by 0.17.0 and analyzed again (%s): %s" % (folder, profile["engine"]),
              outcome["outcome"].engine == "unity-localization" and profile["engine"] == engine
              and [f["format"] for f in profile["file"]] == ["unity-tables"])
        if engine == "unity":
            found = adapter_unity.extract_texts(game, adapter_unity.analyze(game), "en", silent)
            check("...the pre-translation has the original texts of the tables, and the others",
                  {*_lines(320)[0], *story} <= set(found) and not any(t.startswith("[it]") for t in found))
        automatic.restore(game, silent)
        check("...and the game goes back as it was (%s)" % folder, _unchanged(bundles, before))

    # the same with the game's own tables
    rows = json.dumps([{"en": e, "ko": k} for e, k in zip(*_lines(320)[:2])], ensure_ascii=False)
    own = {"Game_Data/resources.assets": fake.serialized_file([fake.text_asset("Texts", rows)], trees=False)}
    for folder, sentences, extra, expected in (
            ("own-few", story[:55], metadata, ("unity-localization", None)),
            ("own-many", story, metadata, ("unity", None)),
            ("own-many-old", story, {}, ("unity-localization", "unity"))):
        profile, _code = prepared(folder, dict(own, **{
            "Game_Data/sharedassets0.assets": fake.serialized_strings(sentences)}, **extra), {"no.bundle": b""})
        check("own tables with 320 texts and %d sentences outside (%s): %s" % (len(sentences), folder, expected[0]),
              (profile.get("engine"), profile.get("texts_left_in")) == expected
              and [f["format"] for f in profile["file"]] == ["unity-assets"])


def _lines(n):
    """n different texts in English, Korean and Italian."""
    animals = ["wolf", "raven", "badger", "salmon", "spider", "falcon", "beetle", "turtle"]
    rows = [(k, animals[k % 8], k // 8 + 2) for k in range(n)]
    return (["The %s guards %d old gates" % (a, m) for _, a, m in rows],
            ["\ub291\ub300\uac00 \ubb38\uc744 \uc9c0\ud0a8\ub2e4 %d" % k for k, _, _ in rows],
            ["Il lupo %s sorveglia %d porte" % (a, m) for _, a, m in rows])


def _asset_texts(path, origin):
    return [t for _, t in adapter_unity_assets.AssetsFile(path, origin).texts()]


def test_own_tables(base):
    en, ko, it = _lines(60)
    fields = json.dumps({"entries": [{"key": "line_%d" % k, "ko": korean, "en": english}
                                     for k, (english, korean) in enumerate(zip(en, ko))]}, ensure_ascii=False, indent=4)
    other = fake.text_asset("Balance", json.dumps({"id": "FORGE", "no": "Nothing to see here", "speed": [1, 2.5e3]}))
    shader = (48, None, fake._string("A shader, not a text"))

    def game(name, extra):
        folder = os.path.join(base, name)
        fake.il2cpp_game(folder, {}, None, extra)
        return folder

    # 1. a field for each language, in a loose file
    loose = fake.serialized_file([shader, fake.text_asset("Texts", fields), other], trees=False, version=23)
    folder = game("fields", {"Game_Data/resources.assets": loose})
    path = os.path.join(folder, "Game_Data", "resources.assets")
    check("own tables: the English field of each entry, not the keys", _asset_texts(path, "en") == en)
    check("own tables: Korean chosen as the source", _asset_texts(path, "ko") == ko)
    _profile, _full, outcome = automatic.analyze_and_translate(folder, "auto", "it", backend="fake", log=silent)
    r = outcome["outcome"]
    new = _asset_texts(path, "en")
    check("own tables: translated without mods", (r.code, r.engine, r.translated_items) ==
          ("OK", "unity-localization", 60) and not os.path.exists(os.path.join(folder, "BepInEx")))
    check("own tables: all the texts replaced, the Korean ones and the other objects identical",
          len(new) == 60 and not set(new) & set(en) and _asset_texts(path, "ko") == ko
          and other[2] in read_file(path) and shader[2] in read_file(path))
    automatic.restore(folder, silent)
    check("own tables: restored identical, no file left", read_file(path) == loose and
          not any("patchsmith" in n for n in os.listdir(os.path.dirname(path))))

    # 2. a file for each language, in a compressed data.unity3d with other files after it
    def pack(texts):
        return json.dumps({"rows": [{"key": "k%d" % k, "text": t} for k, t in enumerate(texts)] +
                           [{"key": "logo", "text": "PatchForge"}]}, ensure_ascii=False, separators=(",", ":"))
    inner = fake.serialized_file([fake.text_asset("texts_en", pack(en)), other, fake.text_asset("texts_ko", pack(ko)),
                                  shader], trees=False)
    last = fake.serialized_file([other, shader], trees=False)
    sounds = bytes(range(256)) * 200
    packed = fake.bundle([("resources.assets", inner), ("level0", last), ("resources.assets.resS", sounds)],
                         "lz4", block=1 << 12)
    f = adapter_unity_assets.AssetsFile(packed, "en")
    check("own tables: a file for each language, without the strings that are the same in all of them",
          [t for _, t in f.texts()] == en and dict(f.languages) == {"en": 60, "ko": 60})
    longer = ["\u00c8 " + t + " \"molto\"\npi\u00f9 lungo" for t in en]
    written = f.serialize({p: t for (p, _), t in zip(f.texts(), longer)})
    nodes = unityfs.Bundle(written).file
    check("own tables: longer texts in data.unity3d, read back", f.reread(written) == longer)
    check("own tables: the inner files after the longer one are identical, wherever they are now",
          nodes["level0"] == last and nodes["resources.assets.resS"] == sounds and
          other[2] in nodes["resources.assets"] and shader[2] in nodes["resources.assets"])
    check("own tables: Korean unchanged after the rewrite", _asset_texts(written, "ko") == ko)
    shorter = f.serialize({f.texts()[0][0]: "Oh"})
    check("own tables: a shorter text keeps every position", len(unityfs.Bundle(shorter).file["resources.assets"]) ==
          len(inner) and f.reread(shorter) == ["Oh"] + en[1:])
    folder = game("packed", {"Game_Data/data.unity3d": packed})
    _profile, _full, outcome = automatic.analyze_and_translate(folder, "en", "it", backend="fake", log=silent)
    path = os.path.join(folder, "Game_Data", "data.unity3d")
    check("own tables: full flow on data.unity3d", outcome["outcome"].code == "OK" and
          not set(_asset_texts(path, "en")) & set(en))
    automatic.restore(folder, silent)
    check("own tables: data.unity3d restored identical", read_file(path) == packed)

    # 3. a block for each language in the same file, with the target language too
    blocks = json.dumps({"languages": [{"code": c, "pages": [{"body": t} for t in texts]}
                                       for c, texts in (("en", en), ("ko", ko), ("it", it))]}, ensure_ascii=False)
    data = fake.serialized_file([fake.text_asset("Notebook", blocks)], trees=False)
    check("own tables: a block for each language", _asset_texts(data, "en") == en)
    folder = game("official", {"Game_Data/sharedassets0.assets": data})
    _profile, _full, outcome = automatic.analyze_and_translate(folder, "en", "it", backend="fake", log=silent)
    check("own tables: Italian already in the game -> nothing written", outcome["outcome"].code == "OFFICIAL" and
          read_file(os.path.join(folder, "Game_Data", "sharedassets0.assets")) == data)
    check("own tables: the official language is found, and only that one",
          [official_language.languages_in_files(folder, "Unity", c)[1]["found"] for c in ("it", "fr")] == [True, False])

    check("own tables: as many as the texts of a whole game, or not", [adapter_unity.whole_game_tables(folder, n)
          for n in (20, 60, 320)] == [False, True, True])  # (XUnity could not start here: unknown metadata version)

    # 4. what is not a table of languages, or is only a small part of the game
    def none(*assets, **options):
        return not _asset_texts(fake.serialized_file(list(assets), trees=False, **options), "en")
    check("own tables: fields called like a language, a single language, broken JSON -> not a table",
          none(other, fake.text_asset("a", '{"it": "The wolf runs", "is": "The raven flies"}'),
               fake.text_asset("b", '{"en": "The wolf runs", "name": "Wolf"}'),
               fake.text_asset("c", '{"en": "The wolf runs", "ko": "\ub298"'), fake.text_asset("d", "[" * 5000)))
    check("own tables: unknown version of the file -> skipped", none(fake.text_asset("Texts", fields), version=24))
    few = json.dumps([{"en": e, "ko": k} for e, k in zip(en[:20], ko)], ensure_ascii=False)
    folder = game("few", {"Game_Data/resources.assets": fake.serialized_file([fake.text_asset("Goals", few)],
                                                                            trees=False)})
    check("own tables: only a few texts -> left to XUnity, which gets them for the pre-translation",
          automatic._prepare_unity_assets(folder, None, "en", "it", silent) is None and
          set(en[:20]) <= set(adapter_unity.extract_texts(folder, adapter_unity.analyze(folder), "en", silent)))

    # the old TextMesh component, from the names that IL2CPP keeps
    metadata = "Game_Data/il2cpp_data/Metadata/global-metadata.dat"
    uses = [adapter_unity.uses_textmesh(game("mesh%d" % k, {metadata: b"\xaf\x1b\xb1\xfa\x00" + names}))
            for k, names in enumerate((b"TextMesh\x00Door\x00", b"myTextMesh\x00", b"TextMesh\x00TMPro.Examples\x00"))]
    check("TextMesh in IL2CPP games: from the metadata, not with TextMeshPro's demonstration classes",
          uses == [True, False, False])


class _Words(backend_module.Backend):
    """A translator that changes every word, also those that it should have left alone."""
    name = "fake"

    def translate_lines(self, lines, orig, dest):
        return [re.sub(r"[^\W\d_]+", lambda m: m.group() + "o", line) for line in lines]


def test_plurals(base):
    """Smart strings: the forms of a plural are translated, the words with which the game chooses them are not."""
    texts = ["You found {count:plural:one golden coin|{} golden coins} in the chest.", "I have {0:plural:an apple|{}}",
             "{0:choose(1|2):one sword|two swords} for {player}", "Good morning"]
    folder = os.path.join(base, "game")
    data = fake.table_bundles([("UI_en", "en", texts)])
    name = "localization-string-tables-english(en)_assets_all.bundle"
    fake.il2cpp_game(folder, {name: data})
    path = next(os.path.join(r, name) for r, _, files in os.walk(folder) if name in files)
    profile, _full, _outcome = automatic.analyze_and_translate(folder, "auto", "it", backend="fake", log=silent)
    new = [t for _, t in adapter_unity_loc.TablesFile(path).texts()]
    check("plurals: in the game's table with their words in place (%s)" % new, len(new) == 4 and all(
        w in " ".join(new) for w in ("{count:plural:", "|{} golden coins}", "{0:choose(1|2):", "|two swords}")))
    p = project.Project(profile, silent)
    p.memory.clear()
    p.translate_texts(texts, _Words(), "en", "it")
    check("plurals: a translator that changes every word does not touch them (%s)" % p.memory.get(texts[0]),
          [p.memory.get(t) for t in texts[:3]] == [
              "Youo foundo {count:plural:oneo goldeno coino|{} goldeno coinso} ino theo chesto.",
              "Io haveo {0:plural:ano appleo|{}}", "{0:choose(1|2):oneo swordo|twoo swordso} foro {player}"])
    p.memory[texts[1]] = "Ho {0:plurale:una mela|{}}"  # (from a version before 0.16.0)
    p.memory[texts[3]] = "Buongiorno"
    p._save_memory()
    lines = []
    project.Project(profile, lines.append).apply()
    new = [t for _, t in adapter_unity_loc.TablesFile(path).texts()]
    check("plurals: one that the game could not read is not written (%s)" % new[1:2], "Buongiorno" in new
          and "Ho {0:plurale:una mela|{}}" not in new and texts[1] in new)
    p = project.Project(profile, silent)
    p.recovery = True
    p.memory.update({texts[0]: "Hai trovato {count:plurale:una moneta|{} monete}",
                     texts[1]: "Ho {0:plurale:una mela|{}}",
                     texts[2]: "{0:choose(1|2):una spada|due spade} per {player}"})
    p._read_machine().clear()
    p._read_machine().update({t: p.memory[t] for t in texts[1:3]})  # (the first one was written by hand)
    redo = p._to_redo(texts[:3], "it")
    check("plurals: the next translation redoes only the broken one of the translator (%s)" % redo,
          list(redo) == [texts[1]])


def main(base, bundle=None):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    # user data (game profiles, translation memory) in the test folder
    project.PROJECT_FOLDER = os.path.join(base, "patchsmith")
    project.DATA_ROOT = project.PROJECT_FOLDER
    for d in ("memory", "profiles"):
        os.makedirs(os.path.join(project.PROJECT_FOLDER, d))
    automatic.PROFILES_FOLDER = os.path.join(project.PROJECT_FOLDER, "profiles")
    menu_words._tables["it"] = {}  # (the texts here are words with a ready translation: see test_rpgmaker_terms)
    test_format(_folder(base, "format"))
    test_languages(_folder(base, "languages"))
    test_one_bundle(_folder(base, "one-bundle"))
    test_renamed_bundle(_folder(base, "renamed-bundle"))
    test_crc(_folder(base, "crc"))
    test_catalog_bin(_folder(base, "catalog-bin"))
    test_refusals(_folder(base, "refusals"))
    test_own_tables(_folder(base, "own-tables"))
    test_small_tables(_folder(base, "small-tables"))
    test_plurals(_folder(base, "plurals"))
    if bundle:
        test_real_bundle(_folder(base, "real"), bundle)
    else:
        print("(no real bundle given: only the tests with the fake bundles)")
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


def _folder(base, name):
    p = os.path.join(base, name)
    os.makedirs(p, exist_ok=True)
    return p


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None) else 1)
