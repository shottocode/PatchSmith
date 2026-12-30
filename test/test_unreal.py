"""Test of the Unreal adapter with a fake game (pak v9 built here, independently of the adapter).

Usage: python -I test/test_unreal.py <empty_temp_folder>
"""
import hashlib
import json
import os
import shutil
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import adapter_unreal  # noqa: E402

OUTCOMES = []
MAGIC_LOCRES = bytes.fromhex("0e147475674a03fc4a15909dc3377f1b")


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def fs(s):  # FString, written here independently
    if not s:
        return struct.pack("<i", 0)
    try:
        b = s.encode("ascii")
        return struct.pack("<i", len(b) + 1) + b + b"\0"
    except UnicodeEncodeError:
        b = s.encode("utf-16-le")
        return struct.pack("<i", -(len(b) // 2 + 1)) + b + b"\0\0"


def locres_v2(entries):
    """entries: [(namespace, key, text)] -> .locres version 2 with deduplicated strings."""
    strings, idx = [], {}
    by_ns = {}
    for ns, k, t in entries:
        if t not in idx:
            idx[t] = len(strings)
            strings.append([t, 0])
        strings[idx[t]][1] += 1
        by_ns.setdefault(ns, []).append((k, t))
    body = struct.pack("<I", len(entries)) + struct.pack("<I", len(by_ns))
    for ns, keys in by_ns.items():
        body += struct.pack("<I", 0x1234) + fs(ns) + struct.pack("<I", len(keys))
        for k, t in keys:
            body += struct.pack("<I", 0x5678) + fs(k) + struct.pack("<Ii", 0x9ABC, idx[t])
    offset = 16 + 1 + 8 + len(body)
    head = MAGIC_LOCRES + b"\x02" + struct.pack("<q", offset) + body
    tail = struct.pack("<i", len(strings)) + b"".join(fs(t) + struct.pack("<i", rc) for t, rc in strings)
    return head + tail


def locmeta(culture):
    return bytes.fromhex("4fee4ca1684855836c4c46bd70da507c") + b"\x00" + fs(culture) + fs(culture + "/Game.locres")


def pak_v9(file):
    """Uncompressed pak v9, built independently of the adapter."""
    body, entries = b"", []
    for name, data in file:
        h = hashlib.sha1(data).digest()
        entry = lambda off, d=data, h=h: (struct.pack("<qqqI", off, len(d), len(d), 0) + h + b"\x00"
                                          + struct.pack("<I", 0))
        entries.append((name, len(body), entry))
        body += entry(0) + data
    idx = fs("../../../") + struct.pack("<i", len(entries)) + b"".join(fs(n) + v(o) for n, o, v in entries)
    tail = (b"\x00" * 16 + b"\x00" + struct.pack("<IIqq", 0x5A6F12E1, 9, len(body), len(idx))
            + hashlib.sha1(idx).digest() + b"\x00" + b"\x00" * 160)
    return body + idx + tail


def pak_v11(files, methods=("Zlib",), version=11):
    """Pak v11 (UE 4.27/UE5), built independently of the adapter: encoded entries, a path hash index (not used) and
    the full directory index. files: [(name, data, method, block size, how)]: method 0 = none, 1.. = methods[i-1]
    (compressed with zlib for Zlib; for Oodle, in blocks of the kind that is not packed); how: "" = encoded with 32-bit numbers,
    "64" = offset and sizes in 64 bits, "listed" = among the entries that could not be encoded. version 12: the names
    of the files in UTF-8, without a terminator."""
    body, encoded, listed, folders = bytearray(), bytearray(), [], {}
    for name, data, method, block, how in files:
        offset = len(body)
        blocks, packed = [], []
        if method:
            chunks = [data[i:i + block] for i in range(0, len(data), block)]
            packed = [zlib.compress(c) if methods[method - 1] == "Zlib" else b"\xcc\x06" + c for c in chunks]
            start = 53 + 4 + 16 * len(packed)
            for c in packed:
                blocks.append((start, start + len(c)))
                start += len(c)
        payload = b"".join(packed) if method else data
        sha1 = hashlib.sha1(data).digest()
        block_list = (struct.pack("<i", len(blocks)) + b"".join(struct.pack("<qq", s, e) for s, e in blocks)
                      if method else b"")

        def entry(at, payload=payload, data=data, method=method, sha1=sha1, block_list=block_list, block=block):
            return (struct.pack("<qqqI", at, len(payload), len(data), method) + sha1 + block_list
                    + struct.pack("<BI", 0, block if method else 0))

        body += entry(0) + payload
        folder, _, file = name.rpartition("/")
        if how == "listed":
            folders.setdefault(folder + "/", []).append((file, -len(listed) - 1))
            listed.append(entry(offset))
            continue
        folders.setdefault(folder + "/", []).append((file, len(encoded)))
        wide = how == "64"
        value = 0x3F | (len(blocks) << 6) | (method << 23)
        value |= 0 if wide else (1 << 31) | (1 << 30) | (1 << 29)
        number = "<Q" if wide else "<I"
        encoded += struct.pack("<I", value) + struct.pack("<I", block)
        encoded += struct.pack(number, offset) + struct.pack(number, len(data))
        if method:
            encoded += struct.pack(number, len(payload))
            if len(blocks) > 1:
                encoded += b"".join(struct.pack("<I", e - s) for s, e in blocks)
    directories = struct.pack("<i", len(folders))
    for folder, items in folders.items():
        directories += fs(folder) + struct.pack("<i", len(items))
        for f, where in items:
            name = fs(f) if version < 12 else struct.pack("<i", len(f.encode("utf-8"))) + f.encode("utf-8")
            directories += name + struct.pack("<i", where)
    path_hashes = b"\x07" * 24  # not read by the adapter
    head = fs("../../../") + struct.pack("<iQ", len(files), 0x1234)
    tail = (struct.pack("<i", len(encoded)) + bytes(encoded) + struct.pack("<i", len(listed)) + b"".join(listed))
    size = len(head) + (4 + 16 + 20) * 2 + len(tail)
    at = len(body) + size
    primary = (head + struct.pack("<iqq", 1, at, len(path_hashes)) + hashlib.sha1(path_hashes).digest()
               + struct.pack("<iqq", 1, at + len(path_hashes), len(directories)) + hashlib.sha1(directories).digest()
               + tail)
    names = b"".join(m.encode("ascii").ljust(32, b"\x00") for m in methods).ljust(160, b"\x00")
    footer = (b"\x00" * 16 + b"\x00" + struct.pack("<IIqq", 0x5A6F12E1, version, len(body), len(primary))
              + hashlib.sha1(primary).digest() + names)
    return bytes(body) + primary + path_hashes + directories + footer


def test_v11(base):
    """Paks v11 of Unreal 4.27 and 5: encoded entries (32 and 64 bits, uncompressed, zlib in one and in more blocks,
    one not encoded); texts compressed with Oodle: the translation, in a v11 patch pak (see also test_oodle)."""
    long_text = os.urandom(20000)
    folder = os.path.join(base, "v11")
    os.makedirs(folder)
    pak = os.path.join(folder, "Test.pak")
    files = [("Proj/Content/a.txt", b"plain text", 0, 0, ""), ("Proj/Content/b.bin", long_text, 0, 0, "64"),
             ("Proj/Content/c.txt", b"zlib one block " * 50, 1, 65536, ""),
             ("Proj/Content/Sub/d.txt", b"zlib several blocks " * 400, 1, 2048, ""),
             ("Proj/Content/e.txt", b"not encoded", 0, 0, "listed")]
    open(pak, "wb").write(pak_v11(files))
    p = adapter_unreal.Pak(pak)
    check("pak v11: names from the directory index, 32/64-bit entries, zlib in one and in more blocks, an entry not "
          "encoded", p.version == 11 and sorted(p.entries) == sorted(n for n, *_ in files)
          and all(p.read_file(n) == d for n, d, *_ in files))

    game = os.path.join(base, "ue5")
    paks = os.path.join(game, "Proj", "Content", "Paks")
    os.makedirs(paks)
    os.makedirs(os.path.join(game, "Engine", "Binaries"))
    english = locres_v2([("UI", "Start", "Start Game"), ("UI", "Quit", "Quit to the desktop")])
    open(os.path.join(paks, "Proj-Windows.pak"), "wb").write(pak_v11([
        ("Proj/Content/Localization/Game/Game.locmeta", locmeta("en"), 0, 0, ""),
        ("Proj/Content/Localization/Game/en/Game.locres", english, 1, 64, ""),
        ("Proj/Content/Localization/Game/de/Game.locres", locres_v2([("UI", "Start", "Spiel starten")]), 1, 64, "")],
        methods=("Oodle",)))
    open(os.path.join(paks, "Proj-Windows.utoc"), "wb").write(b"iostore")
    n = adapter_unreal.install(game, "it", "test", {"Start Game": "Inizia partita",
                                                    "Quit to the desktop": "Esci al desktop"}, silent)
    written = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    translated = adapter_unreal.read_locres(written.read_file("Proj/Content/Localization/Game/en/Game.locres"))
    check("UE5, texts compressed with Oodle: blocks of 64 bytes and the rest, texts translated in a v11 patch pak",
          n == 2 and written.version == 11 and len(english) > 128
          and [s for s, _ in translated["strings"]] == ["Inizia partita", "Esci al desktop"])
    path = os.path.join(paks, "Proj-Windows.pak")
    data = bytearray(open(path, "rb").read())
    data[data.index(b"\xcc\x06") + 1] = 5  # a kind of Oodle that Unreal does not use
    open(path, "wb").write(data)
    pak, said = adapter_unreal.Pak(path), []
    for name in pak.entries:
        try:
            pak.read_file(name)
        except adapter_unreal.UnrealError as e:
            said.append(str(e))
    check("damaged Oodle data: an error said clearly, only for that file", len(said) == 1
          and "damaged Oodle data" in said[0])


def test_v12(base):
    """Paks v12 of the latest Unreal 5: like v11, with the names of the files in UTF-8."""
    game = os.path.join(base, "v12")
    paks = os.path.join(game, "Proj", "Content", "Paks")
    os.makedirs(paks)
    pak = os.path.join(paks, "Proj-Windows.pak")
    name = "Proj/Content/Localization/Game/en/Game.locres"
    files = [("Proj/Content/Localization/Game/Game.locmeta", locmeta("en"), 0, 0, ""),
             (name, locres_v2([("UI", "Start", "Start Game")]), 1, 64, ""),
             ("Proj/Content/Données/été.txt", b"accents", 0, 0, ""), ("Proj/Content/b.bin", b"x" * 99, 0, 0, "64")]
    with open(pak, "wb") as f:
        f.write(pak_v11(files, version=12))
    p = adapter_unreal.Pak(pak)
    check("pak v12: names in UTF-8, files read", p.version == 12 and set(p.entries) == {n for n, *_ in files}
          and all(p.read_file(n) == d for n, d, *_ in files))
    before = {f: open(os.path.join(paks, f), "rb").read() for f in os.listdir(paks)}
    adapter_unreal.install(game, "it", "test", {"Start Game": "Inizia partita"}, silent)
    written = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    check("pak v12: patch pak written in version 12", written.version == 12 and "Inizia partita" in [
        s for s, _ in adapter_unreal.read_locres(written.read_file(name))["strings"]])
    adapter_unreal.uninstall(game, silent)
    check("pak v12: restored", {f: open(os.path.join(paks, f), "rb").read() for f in os.listdir(paks)} == before)
    adapter_unreal.write_pak(pak + ".tmp", p, [("Proj/Content/è/日本.txt", b"abc")])
    check("pak v12: names with accents and ideograms written and read back",
          adapter_unreal.Pak(pak + ".tmp").read_file("Proj/Content/è/日本.txt") == b"abc")
    data = pak_v11(files, version=13)
    with open(pak, "wb") as f:
        f.write(data)
    try:
        adapter_unreal.Pak(pak)
        check("pak of a version still unknown: refused", False)
    except adapter_unreal.UnrealError as e:
        check("pak of a version still unknown: refused", "version 13" in str(e))


def test_regions(base):
    """The .locmeta says "en" and the paks only have en-US and en-GB."""
    choose = adapter_unreal.same_language_culture
    check("culture to translate: the native one, the language without a region, the best region",
          choose("en", ["de", "en-GB", "en-US", "en"]) == "en" and choose("en", ["en-AU", "en-GB", "en-US"]) == "en-US"
          and choose("en", ["en-AU", "en-GB"]) == "en-GB" and choose("en-US", ["en", "en-GB"]) == "en"
          and choose("fr", ["fr-CA", "fr-FR"]) == "fr-FR" and choose("ja", ["ja-JP", "en"]) == "ja-JP"
          and choose("zh-Hans", ["zh-TW", "zh-CN"]) == "zh-CN" and choose("de", ["en", "fr"]) is None)
    game = os.path.join(base, "regions")
    paks = os.path.join(game, "Proj", "Content", "Paks")
    os.makedirs(paks)
    root = "Proj/Content/Localization/Game/"
    english = [("UI", "Start", "Start Game"), ("UI", "Color", "Color of the armor")]
    british = [("UI", "Start", "Start Game"), ("UI", "Color", "Colour of the armoür")]

    def write(british_texts, us="en-US"):
        with open(os.path.join(paks, "Proj-Windows.pak"), "wb") as f:
            f.write(pak_v9([(root + "Game.locmeta", locmeta("en")), (root + "en-GB/Game.locres",
                                                                     locres_v2(british_texts)),
                            (root + us + "/Game.locres", locres_v2(english)),
                            (root + "de/Game.locres", locres_v2([("UI", "Start", "Spiel starten"),
                                                                 ("UI", "Color", "Rüstungsfarbe")]))]))

    write(british)
    before = sorted(os.listdir(paks)) + sorted(os.listdir(game))
    sources, texts, culture = adapter_unreal.texts_to_translate(game, silent)
    check("native language only with regions: the American one is translated", culture == "en-US"
          and [x[1] for x in sources] == [root + "en-US/Game.locres"] and texts == ["Start Game", "Color of the armor"])
    chars, cultures = adapter_unreal.culture_chars(game, {culture})
    check("the letters of the other languages: without the other regions of the original one", cultures == ["de"]
          and "ü" in chars)
    memory = {"Start Game": "Inizia partita", "Color of the armor": "Colore"}
    adapter_unreal.install(game, "it", "test", memory, silent)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    manifest = adapter_unreal.read_manifest(game)
    check("the other region with the same texts gets the translation too: which one is loaded depends on the PC",
          sorted(pak.entries) == [root + "en-GB/Game.locres", root + "en-US/Game.locres"]
          and pak.read_file(root + "en-GB/Game.locres") == pak.read_file(root + "en-US/Game.locres")
          and manifest["cultures"] == ["en-US", "en-GB"] and list(manifest["sources"]) == [root + "en-US/Game.locres"]
          and adapter_unreal.current_sources(game, manifest) == manifest["sources"])
    adapter_unreal.uninstall(game, silent)
    check("regions: restored", sorted(os.listdir(paks)) + sorted(os.listdir(game)) == before)
    write(british[:1])
    adapter_unreal.install(game, "it", "test", memory, silent)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    check("a region with other texts is left alone", list(pak.entries) == [root + "en-US/Game.locres"])
    adapter_unreal.uninstall(game, silent)
    write(british, us="en")
    adapter_unreal.install(game, "it", "test", memory, silent)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    check("with the native culture in the paks: only that one, as before",
          list(pak.entries) == [root + "en/Game.locres"])
    adapter_unreal.uninstall(game, silent)
    more = "Proj/Content/Localization/DLC/"
    with open(os.path.join(paks, "Proj-DLC.pak"), "wb") as f:
        f.write(pak_v9([(more + "DLC.locmeta", locmeta("en")),
                        (more + "en-US/DLC.locres", locres_v2([("DLC", "One", "Another chapter")]))]))
    adapter_unreal.install(game, "it", "test", memory, silent)
    manifest = adapter_unreal.read_manifest(game)
    old = {k: v for k, v in manifest.items() if k != "cultures"}  # (as version 0.4.0, which did not look at regions)
    old["sources"] = {root + "en/Game.locres": manifest["sources"][root + "en/Game.locres"]}
    check("installed by version 0.4.0, without the texts that only have a region: not a game that was updated",
          len(manifest["sources"]) == 2 and adapter_unreal.current_sources(game, manifest) == manifest["sources"]
          and adapter_unreal.current_sources(game, old) == old["sources"])
    adapter_unreal.uninstall(game, silent)


JAPANESE = ["\u6751\u306e\u9580\u306f\u9589\u307e\u3063\u3066\u3044\u308b\u3002%d" % i for i in range(20)]
ENGLISH = ["The village gate is closed now, number %d." % i for i in range(20)]
FRENCH = ["La porte du village est ferm\u00e9e, num\u00e9ro %d." % i for i in range(20)]
ROOT = "Proj/Content/Localization/Game/"


def game_in(folder, native, languages, program=None, containers=False):
    """A game with a .locres for each of the languages {culture: texts} and, if given, its program."""
    paks = os.path.join(folder, "Proj", "Content", "Paks")
    os.makedirs(paks)
    os.makedirs(os.path.join(folder, "Engine", "Binaries"))
    files = [(ROOT + "Game.locmeta", locmeta(native))] if native else []
    files += [("%s%s/Game.locres" % (ROOT, c), locres_v2([("Talk", "K%d" % i, s) for i, s in enumerate(texts)]))
              for c, texts in languages.items()]
    open(os.path.join(paks, "Proj-Windows.pak"), "wb").write(pak_v9(files))
    if containers:
        open(os.path.join(paks, "Proj-Windows.utoc"), "wb").write(b"iostore")
    if program is not None:
        path = os.path.join(folder, "Proj", "Binaries", "Win64")
        os.makedirs(path)
        open(os.path.join(path, "Proj-Win64-Shipping.exe"), "wb").write(b"MZ" + b"\x00" * 5000 + program)
        open(os.path.join(path, "Launcher.exe"), "wb").write(b"MZ")
    return paks


def translated_files(paks):
    """{name of a .locres in the patch pak: its texts}."""
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    return {n: [s for s, _ in adapter_unreal.read_locres(pak.read_file(n))["strings"]] for n in pak.entries
            if n.endswith(".locres")}


def test_priority(base):
    """The patches of the game in the order of their numbers, as Unreal mounts them."""
    paks = game_in(os.path.join(base, "priority"), "en", {"en": ENGLISH})
    names = ["Proj-Windows_10_P.pak", "Proj-Windows_2_P.pak", "Proj-Windows_P.pak", "Proj-Windows_0_P.pak",
             "pakchunk1-Windows.pak", "ZZ-Windows.pak"]
    for name in names:
        open(os.path.join(paks, name), "wb").write(pak_v9([(ROOT + "en/Game.locres", locres_v2(
            [("Talk", "K0", "From " + name)]))]))
    game = os.path.join(base, "priority")
    order = [os.path.basename(p) for p in adapter_unreal._paks(game)]
    source = adapter_unreal.find_locres(game)[0]
    check("order of the paks: patches after the others, by number (_10_P after _2_P; _0_P like _P)",
          order == ["pakchunk1-Windows.pak", "Proj-Windows.pak", "ZZ-Windows.pak", "Proj-Windows_0_P.pak",
                    "Proj-Windows_P.pak", "Proj-Windows_2_P.pak", "Proj-Windows_10_P.pak"]
          and os.path.basename(source[0].path) == "Proj-Windows_10_P.pak"
          and adapter_unreal.priority(adapter_unreal.pak_name("it")) > adapter_unreal.priority(names[0]))


def translate(folder, origin="auto", dest="it", log=silent):
    """Analyze and translate with the test translator: (profile path, Outcome)."""
    from patchsmith import auto as automatic
    outcome = {"results": []}
    path, _ = automatic._prepare_unreal(folder, automatic.find_profile(folder), origin, dest, outcome, log, "fake")
    if path:
        automatic.unreal_full(path, log, backend="fake", outcome=outcome)
    return path, outcome["outcome"]


def test_native(base):
    """Games whose native language is not English: which language gives way to the translation, and what is said."""
    from patchsmith import auto as automatic, checks, outcome
    game = os.path.join(base, "japanese")
    languages = {"ja": JAPANESE, "en": ENGLISH, "fr": FRENCH}
    paks = game_in(game, "ja", languages)
    choose = adapter_unreal.culture_to_replace
    check("Japanese game with all of its texts in English too: English, or the language chosen by the player if the "
          "game has it", [choose(game), choose(game, "en"), choose(game, "ja"), choose(game, "fr"), choose(game, "de")]
          == ["en", "en", "ja", "fr", "en"] and [choose(game, "auto", x) for x in ("ja", "en", "fr")]
          == ["ja", "ja", "en"])
    cases = {"partial": {"ja": JAPANESE, "en": ENGLISH[:10]}, "none": {"ja": JAPANESE, "fr": FRENCH},
             "copied": {"ja": JAPANESE, "en": JAPANESE[:15] + ENGLISH[15:]}, "lost": {"en": ENGLISH, "fr": FRENCH}}
    for name, items in cases.items():
        game_in(os.path.join(base, name), "ja", items)
    check("English with half of the texts, missing, or with most of them still in Japanese: the native language",
          [choose(os.path.join(base, n)) for n in ("partial", "none", "copied", "lost")] == ["ja", "ja", "ja", "en"])

    before = {f: open(os.path.join(paks, f), "rb").read() for f in os.listdir(paks)}
    lines = []
    path, e = translate(game, log=lines.append)
    text = outcome.window(e, "translate")["text"]
    manifest = adapter_unreal.read_manifest(game)
    check("translated in the place of English, and the window names the language to select",
          list(translated_files(paks)) == [ROOT + "en/Game.locres"] and e.code == "OK"
          and e.extra["original_language"] == "English (en)" and "select English (en)" in text
          and "usually" not in text and any("English" in x for x in lines))
    check("the language replaced is remembered: the game is not taken for an updated one, and Reapply keeps it",
          adapter_unreal.current_sources(game, manifest) == manifest["sources"]
          and [p.code for p in checks.check(path, apply=False, log=silent, events=[])] == []
          and automatic.unreal_full(path, silent, network=False, backend="fake", outcome={})
          and list(translated_files(paks)) == [ROOT + "en/Game.locres"])
    _, e = translate(game, "ja")
    check("From: Japanese: that one is replaced, and it is the one to select",
          list(translated_files(paks)) == [ROOT + "ja/Game.locres"] and e.extra["original_language"] == "Japanese (ja)")
    # a profile and a translation made up to version 0.7.1: Reapply does not change language on its own
    profile = json.load(open(path, encoding="utf-8"))
    json.dump({k: v for k, v in profile.items() if k != "replaced_language"}, open(path, "w", encoding="utf-8"))
    said = {}
    automatic.unreal_full(path, silent, network=False, backend="fake", outcome=said)
    manifest = adapter_unreal.read_manifest(game)
    old = {k: v for k, v in manifest.items() if k != "culture"}
    check("translated by an earlier version: Reapply leaves it where it was, and says which language it is",
          list(translated_files(paks)) == [ROOT + "ja/Game.locres"] and said["outcome"].code == "OK"
          and said["outcome"].extra["original_language"] == "Japanese (ja)"
          and adapter_unreal.current_sources(game, old) == old["sources"])
    # ...and so does "Analyze and translate", or the saved translations and the fixes would be of no use
    path, _ = translate(game)
    json.dump({k: v for k, v in json.load(open(path, encoding="utf-8")).items() if k != "replaced_language"},
              open(path, "w", encoding="utf-8"))
    adapter_unreal.uninstall(game, silent)
    automatic.unreal_full(path, silent, network=False, backend="fake", outcome={})
    kept = translate(game)[1].extra, list(translated_files(paks))
    memory = automatic.memory_path(json.load(open(path, encoding="utf-8")), True)
    os.replace(memory, memory + ".old")
    again = translate(game)[1].extra, list(translated_files(paks))
    check("Analyze and translate too keeps the language already replaced; without saved translations it chooses (%s)"
          % (kept,), kept == ({"original_language": "Japanese (ja)"}, [ROOT + "ja/Game.locres"])
          and again == ({"original_language": "English (en)"}, [ROOT + "en/Game.locres"]))
    adapter_unreal.uninstall(game, silent)
    check("Japanese game: restored", {f: open(os.path.join(paks, f), "rb").read() for f in os.listdir(paks)} == before)

    # two folders of texts with different languages: the window names the language of most texts
    game = os.path.join(base, "two-folders")
    paks = game_in(game, "en", {"en": ENGLISH})
    addon = ROOT.replace("/Game/", "/Addon/")
    open(os.path.join(paks, "Addon-Windows.pak"), "wb").write(pak_v9([
        (addon + "Addon.locmeta", locmeta("de")),
        (addon + "de/Addon.locres", locres_v2([("Talk", "A%d" % i, "Das Tor ist zu %d" % i) for i in range(3)]))]))
    path, e = translate(game)
    logs = os.path.join(os.environ["LOCALAPPDATA"], "Proj", "Saved", "Logs", "Proj.log")
    check("a small folder of texts in German and the game in English: English is the one to select",
          adapter_unreal.read_manifest(game)["cultures"] == ["en", "de"] and not os.path.exists(logs)
          and e.extra["original_language"] == "English (en)")

    game = os.path.join(base, "english")
    paks = game_in(game, "en", {"en": ENGLISH, "ja": JAPANESE, "fr": FRENCH})
    path, e = translate(game)
    profile = json.load(open(path, encoding="utf-8"))
    check("game in English: as always, also if English is chosen", choose(game) is None and choose(game, "en") is None
          and choose(game, "de") is None and "replaced_language" not in profile and e.extra == {} and e.code == "OK"
          and "usually English" in outcome.window(e, "translate")["text"]
          and list(translated_files(paks)) == [ROOT + "en/Game.locres"])
    _, e = translate(game, "fr", "es")
    check("game in English translated from French: French is the one replaced",
          e.extra["original_language"] == "French (fr)" and adapter_unreal.read_manifest(game)["cultures"] == ["fr"])


def test_ignored(base):
    """Unreal 5.6 or later with IoStore: the game may refuse a pak without its container."""
    from patchsmith import auto as automatic, outcome
    words = adapter_unreal.MISSING_CONTAINER_WORDS.encode("utf-16-le")
    may = adapter_unreal.may_ignore_pak
    games = {"new": (words, True), "allowed": (words + "pak.AllowMissingUToc".encode("utf-16-le"), True),
             "older": (b"", True), "no-containers": (words, False), "no-program": (None, True)}
    for name, (program, containers) in games.items():
        game_in(os.path.join(base, "[%s] game" % name), "en", {"en": [
            "The village gate is closed now, number %d." % i for i in range(adapter_unreal.FEW_TEXTS)]}, program,
            containers)
    folders = {n: os.path.join(base, "[%s] game" % n) for n in games}
    check("recognized only with both the containers and the error in the program, whatever its settings",
          {n: may(f) for n, f in folders.items()} == {"new": True, "allowed": True, "older": False,
                                                       "no-containers": False, "no-program": False}
          and may(os.path.join(folders["new"], "Proj")) and not may(os.path.join(base, "missing")))
    game = folders["new"]
    asked = [p for p in automatic.preflight_checks(game, "fake", "translate", "auto", "it")
             if p.code == "MAY_BE_IGNORED"]
    check("asked before a long translation, not for the other games", len(asked) == 1 and asked[0].action == "continue"
          and asked[0].message == automatic.MAY_BE_IGNORED and not any(
              p.code == "MAY_BE_IGNORED" for f in (folders["older"], folders["no-containers"])
              for p in automatic.preflight_checks(f, "fake", "translate", "auto", "it")))
    lines = []
    path, e = translate(game, log=lines.append)
    text = outcome.window(e, "translate")["text"]
    check("said again at the end: not a plain OK, how to see it and what to do", e.code == "PARTIAL" and e.written
          and e.translated_items == adapter_unreal.FEW_TEXTS and e.reason == automatic.LEFT_IN["ignored"]
          and e.reason in text
          and "usually English" in text and any(automatic.MAY_BE_IGNORED in x for x in lines))
    check("once the translation is there it is not asked again, and only the .pak was added",
          not any(p.code == "MAY_BE_IGNORED" for p in automatic.preflight_checks(game, "fake", "translate", "auto",
                                                                                 "it"))
          and sorted(os.listdir(os.path.join(game, "Proj", "Content", "Paks")))
          == ["Proj-Windows.pak", "Proj-Windows.utoc", adapter_unreal.pak_name("it")])
    said = {}
    automatic.unreal_full(path, silent, network=False, backend="fake", outcome=said)
    check("Reapply says it too", said["outcome"].code == "PARTIAL" and said["outcome"].reason == e.reason)
    _, e = translate(folders["older"])
    check("an older Unreal with containers: a plain OK as always", e.code == "OK" and e.extra == {})


def test_container(base):
    """Unreal 5.6 or later with IoStore: an empty container is written together with the pak."""
    from patchsmith import auto as automatic, unreal_iostore, unreal_texts
    # the header of the container of a real game without packages of its own, and the hash that Unreal wrote for it
    real = bytes.fromhex("6e436f4905000000dd7d6e0c0c0d9083") + bytes(28) + struct.pack("<QQI", 60, 4, 0)
    check("BLAKE3: the examples of its authors and the hash written by Unreal",
          unreal_iostore._blake3(b"").hex() == "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"
          and unreal_iostore._blake3(b"abc").hex() == "6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85"
          and unreal_iostore._blake3(real)[:20].hex() == "b0521fabdba1684c7b5e6275ab2de2ffaf817b1b")
    words = adapter_unreal.MISSING_CONTAINER_WORDS.encode("utf-16-le")

    def game(name, version=8, header=5, flags=0, chunk=6):
        folder = os.path.join(base, name)
        paks = game_in(folder, "en", {"en": ["The village gate is closed now, number %d." % i for i in range(
            adapter_unreal.FEW_TEXTS)]}, words, True)
        data = b"nCoI" + struct.pack("<I", header) + real[8:]
        toc = b"-==--==--==--==-" + struct.pack("<I9I", version, 144, 1, 1, 12, 0, 32, 65536, 0, 1) + real[8:16]
        toc += bytes(16) + struct.pack("<IIQII", flags, 1, (1 << 64) - 1, 0, 0) + bytes(40)
        toc += real[8:16] + bytes((0, 0, 0, chunk)) + bytes(5) + len(data).to_bytes(5, "big") + struct.pack("<i", -1)
        toc += bytes(5) + 2 * len(data).to_bytes(3, "little") + b"\0" + bytes(24 if version >= 8 else 33)
        if flags & 4:  # signed
            toc += struct.pack("<i", 0) + bytes(20)
        open(os.path.join(paks, "Proj-Windows.utoc"), "wb").write(toc)
        open(os.path.join(paks, "Proj-Windows.ucas"), "wb").write(data)
        return folder, paks

    folder, paks = game("known")
    before = {n: open(os.path.join(paks, n), "rb").read() for n in os.listdir(paks)}
    stem, lines = adapter_unreal.pak_name("it")[:-4], []
    asked = [p.code for p in automatic.preflight_checks(folder, "fake", "translate", "auto", "it")]
    path, e = translate(folder, log=lines.append)
    three = sorted(stem + x for x in (".pak", ".ucas", ".utoc"))
    check("a container with the pak: no question before the translation, the three files in the manifest",
          "MAY_BE_IGNORED" not in asked and not any(automatic.MAY_BE_IGNORED in x for x in lines) and e.written
          and sorted(set(os.listdir(paks)) - set(before)) == three
          and sorted(adapter_unreal.read_manifest(folder)["file"]) == ["Proj/Content/Paks/" + n for n in three])
    with unreal_iostore.Container(os.path.join(paks, stem + ".utoc")) as c:
        data = c.read_chunk(0)
        check("the container: same format as the game's, one chunk with its list of packages, empty, and an "
              "identifier of its own", (c.version, c.count, c.kind(0), c.names) == (8, 1, 6, {})
              and data[:8] + data[16:] == real[:8] + real[16:] and data[8:16] == c._ids[:8] != real[8:16]
              and unreal_iostore.formats(c) == (8, 5)
              and os.path.getsize(os.path.join(paks, stem + ".ucas")) == 64)
    check("the containers of the game stay the only ones that are read", [os.path.basename(p) for p in
          unreal_texts._containers(folder)] == ["Proj-Windows.utoc"]
          and adapter_unreal.container_formats(os.path.join(folder, "Proj")) == (8, 5))
    adapter_unreal.install(folder, "es", "test", {}, silent)
    check("another language: its three files take the place of the others",
          sorted(set(os.listdir(paks)) - set(before)) == [n.replace("_it_", "_es_") for n in three])
    adapter_unreal.uninstall(folder, silent)
    check("restored: as it was", {n: open(os.path.join(paks, n), "rb").read() for n in os.listdir(paks)} == before
          and not adapter_unreal.manifest_present(folder))
    open(os.path.join(paks, stem + ".ucas"), "wb").write(b"of someone else")
    try:
        adapter_unreal.install(folder, "it", "test", {}, silent)
        said = ""
    except adapter_unreal.UnrealError as e:
        said = str(e)
    check("a file with the same name that is not PatchSmith's: not touched, nothing written", stem + ".ucas" in said
          and set(os.listdir(paks)) - set(before) == {stem + ".ucas"}
          and open(os.path.join(paks, stem + ".ucas"), "rb").read() == b"of someone else")

    folder, paks = game("mods")  # the texts that win are in a pak of a subfolder
    os.makedirs(os.path.join(paks, "~mods"))
    shutil.copy(os.path.join(paks, "Proj-Windows.pak"), os.path.join(paks, "~mods", "Fan_P.pak"))
    adapter_unreal.install(folder, "it", "test", {}, silent)
    added = sorted(os.listdir(os.path.join(paks, "~mods")))
    adapter_unreal.uninstall(folder, silent)
    check("texts in a pak of a subfolder: the container is written there too, and taken away",
          added == sorted(three + ["Fan_P.pak"]) and not adapter_unreal.may_ignore_pak(folder)
          and os.listdir(os.path.join(paks, "~mods")) == ["Fan_P.pak"])

    folder, paks = game("before-5.5", 6, 3)
    adapter_unreal.install(folder, "it", "test", {}, silent)
    check("an older format: longer hashes, shorter header", os.path.getsize(os.path.join(paks, stem + ".utoc")) == 215
          and os.path.getsize(os.path.join(paks, stem + ".ucas")) == 48)
    found = {}
    for name, args in {"newer": (8, 6), "newer-toc": (9, 5), "signed": (8, 5, 4), "no-header": (8, 5, 0, 1)}.items():
        folder, paks = game(name, *args)
        adapter_unreal.install(folder, "it", "test", {}, silent)
        found[name] = adapter_unreal.may_ignore_pak(folder), os.path.exists(os.path.join(paks, stem + ".utoc"))
    check("a format that is not known, or signed: only the pak, and the question before the translation (%s)" % found,
          set(found.values()) == {(True, False)})


def create_game(base):
    paks = os.path.join(base, "Proj", "Content", "Paks")
    os.makedirs(paks)
    os.makedirs(os.path.join(base, "Engine", "Binaries"))
    entries_en = [("UI", "Start", "Start Game"), ("UI", "Quit", "Quit"),
                  ("ST_Help", "Tip1", "Press {key} to <Bold>jump</>"),
                  ("ST_Help", "Tip2", "Can be interrupted;-;Knocks back enemies"), ("", "Num", "100"),
                  ("UI", "Start2", "Start Game")]
    file = [("Proj/Content/Localization/Game/Game.locmeta", locmeta("en")),
            ("Proj/Content/Localization/Game/en/Game.locres", locres_v2(entries_en)),
            ("Proj/Content/Localization/Game/de/Game.locres", locres_v2([("UI", "Start", "Spiel starten")])),
            ("Proj/Content/Maps/Level.umap", b"map" * 100)]
    open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb").write(pak_v9(file))
    return paks


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    adapter_unreal.game_open = lambda c: False
    from patchsmith import project
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    project.DATA_ROOT = os.path.join(base, "data_folder")  # (these games have few texts: their assets are read too)
    game = os.path.join(base, "game")
    paks = create_game(game)
    before = sorted(os.listdir(paks)) + sorted(os.listdir(game))

    info = adapter_unreal.analyze(game)
    check("analysis: one v9 pak, no problems", info["versions"] == [9] and not info["problems"])
    sources = adapter_unreal.find_locres(game)
    check("finds only the .locres of the original language (en)", [s[1] for s in sources]
              == ["Proj/Content/Localization/Game/en/Game.locres"])
    _, texts, culture = adapter_unreal.texts_to_translate(game, silent)
    check("texts to translate, language (.locmeta)", culture == "en" and "Start Game" in texts and "100" not in texts)

    original = sources[0][0].read_file(sources[0][1])
    locres_info = adapter_unreal.read_locres(original)
    check("identical .locres round-trip",
          adapter_unreal.write_locres(locres_info, [s for s, _ in locres_info["strings"]]) == original)

    memory = {"Start Game": "Inizia partita", "Quit": "Esci",
              "Press {key} to <Bold>jump</>": "Premi {key} per <Bold>saltare</>",
              "Can be interrupted;-;Knocks back enemies": "Può essere interrotto;-;Respinge i nemici"}
    n = adapter_unreal.install(game, "it", "test", memory, silent)
    new_pak = os.path.join(paks, adapter_unreal.pak_name("it"))
    check("patch pak written (4 phrases translated)", n == 4 and os.path.exists(new_pak))
    was_read = adapter_unreal.Pak(new_pak)
    translated = adapter_unreal.read_locres(was_read.read_file("Proj/Content/Localization/Game/en/Game.locres"))
    translated_texts = [s for s, _ in translated["strings"]]
    check("translated locres: identical keys and header", translated["keys"] == locres_info["keys"]
              and translated["head"] == locres_info["head"])
    check("translated locres: texts, placeholders and accents", "Inizia partita" in translated_texts
              and "100" in translated_texts and "Premi {key} per <Bold>saltare</>" in translated_texts
              and "Può essere interrotto;-;Respinge i nemici" in translated_texts)
    check("original pak not touched", sorted(os.listdir(paks)) == sorted(before[:1] + [adapter_unreal.pak_name("it")]))

    lines = []
    adapter_unreal.state(game, lines.append)
    check("state: pak present and intact", any(r.strip().startswith("OK") for r in lines))
    check("new typographic punctuation -> ASCII, truncating characters -> discarded",
              adapter_unreal._adapt("L’arma…", set()) == "L'arma..."
              and adapter_unreal._adapt("L’arma", {"’"}) == "L’arma"
              and adapter_unreal._adapt("a\x00b", set()) is None and adapter_unreal._adapt("a￿b", set()) is None)

    # language change: the old pak is replaced
    adapter_unreal.install(game, "es", "test", {"Start Game": "Iniciar"}, silent)
    check("language change: pak it removed, pak es written",
          os.path.exists(os.path.join(paks, adapter_unreal.pak_name("es"))) and not os.path.exists(new_pak))

    # uninstall: everything as before
    adapter_unreal.uninstall(game, silent)
    check("uninstall: folders identical to before", sorted(os.listdir(paks)) + sorted(os.listdir(game)) == before)

    # pak with the same name not created by us: not overwritten
    open(new_pak, "wb").write(b"someone else's")
    try:
        adapter_unreal.install(game, "it", "test", memory, silent)
        check("someone else's pak: not overwritten", False)
    except adapter_unreal.UnrealError:
        check("someone else's pak: not overwritten", open(new_pak, "rb").read() == b"someone else's")
    os.remove(new_pak)

    # pak changed by others after the install: left in place
    adapter_unreal.install(game, "it", "test", memory, silent)
    from patchsmith import __version__
    check("manifest with the PatchSmith version (for the check after playing)",
              adapter_unreal.read_manifest(game).get("patchsmith_version") == __version__)
    open(new_pak, "ab").write(b"x")
    adapter_unreal.uninstall(game, silent)
    check("pak changed by others: left in place", os.path.exists(new_pak))
    os.remove(new_pak)

    # tampered manifest: nothing deleted
    forged = {"patchsmith": True, "file": {"Proj/Content/Paks/Proj-WindowsNoEditor.pak": "0" * 64}}
    open(os.path.join(game, adapter_unreal.MANIFEST), "w").write(json.dumps(forged))
    try:
        adapter_unreal.uninstall(game, silent)
        check("tampered manifest: refused", False)
    except adapter_unreal.UnrealError:
        check("tampered manifest: original pak intact",
              os.path.exists(os.path.join(paks, "Proj-WindowsNoEditor.pak")))
    os.remove(os.path.join(game, adapter_unreal.MANIFEST))

    # install interrupted after the manifest and before putting the pak in place: everything is restored
    adapter_unreal.install(game, "it", "test", memory, silent)
    real_replace = os.replace

    def replace_interrupted(a, b):
        if b.endswith(".pak"):
            raise KeyboardInterrupt
        return real_replace(a, b)

    adapter_unreal.os.replace = replace_interrupted
    try:
        adapter_unreal.install(game, "it", "test", dict(memory, Quit="Abbandona"), silent)
    except KeyboardInterrupt:
        pass
    finally:
        adapter_unreal.os.replace = real_replace
    adapter_unreal.uninstall(game, silent)
    check("installation interrupted: the restore removes everything",
          sorted(os.listdir(paks)) + sorted(os.listdir(game)) == before)

    # signed paks (.sig): refused
    sig = os.path.join(paks, "Proj-WindowsNoEditor.sig")
    open(sig, "wb").write(b"signature")
    try:
        adapter_unreal.install(game, "it", "test", memory, silent)
        check("signed paks: refused", False)
    except adapter_unreal.UnrealError:
        check("signed paks: refused", not os.path.exists(new_pak))
    os.remove(sig)

    # game update: the status reports it
    adapter_unreal.install(game, "it", "test", memory, silent)
    open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb").write(pak_v9([
        ("Proj/Content/Localization/Game/Game.locmeta", locmeta("en")),
        ("Proj/Content/Localization/Game/en/Game.locres",
         locres_v2([("UI", "Start", "Start Game"), ("UI", "New", "New Quest")]))]))
    lines = []
    adapter_unreal.state(game, lines.append)
    check("game updated: reported", any("has been updated" in r for r in lines))
    adapter_unreal.uninstall(game, silent)

    test_v11(base)
    test_v12(base)
    test_regions(base)
    test_priority(base)
    test_native(base)
    test_ignored(base)
    test_container(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
