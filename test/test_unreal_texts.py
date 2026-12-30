"""Test of the Unreal games without .locres files: their texts are read from the cooked assets and translated with a
.locres added in the patch pak. Fake paks, assets and IoStore containers, built here independently of the adapter.

Usage: python -I test/test_unreal_texts.py <empty_temp_folder>
"""
import hashlib
import json
import os
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import adapter_unreal, checks, interruption, language_unreal, project, unreal_texts  # noqa: E402
from patchsmith import auto as automatic, unreal_assets, unreal_iostore  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def fs(s, empty=b"\x00\x00\x00\x00"):  # FString
    if not s:
        return empty
    if s.isascii():
        return struct.pack("<i", len(s) + 1) + s.encode("ascii") + b"\x00"
    b = s.encode("utf-16-le")
    return struct.pack("<i", -(len(b) // 2 + 1)) + b + b"\x00\x00"


# --- texts in the assets ----------------------------------------------------------------------------------------------

def guid(source):
    return hashlib.md5(source.encode("utf-8")).hexdigest().upper()


def text(source, key=None, namespace="", flags=8, empty=b"\x00\x00\x00\x00"):
    """An FText with a key (history 0)."""
    return struct.pack("<IB", flags, 0) + fs(namespace, empty) + fs(key or guid(source)) + fs(source)


def fixed_text(source):
    """An FText without a key: Unreal never translates it."""
    return struct.pack("<IBI", 2, 0xFF, 1) + fs(source)


def constant(s):
    return b"\x1f" + s.encode("ascii") + b"\x00" if s.isascii() else b"\x34" + s.encode("utf-16-le") + b"\x00\x00"


def code_text(source, key, namespace=""):
    """The same text written in a Blueprint graph."""
    return b"\x29\x01" + constant(source) + constant(key) + constant(namespace)


def table(namespace, entries):
    return b"\x01\x02\x03\x04" * 3 + fs(namespace) + struct.pack("<i", len(entries)) + \
        b"".join(fs(k) + fs(s) for k, s in entries) + b"\xc1\x83\x2a\x9e"


def header(classes, described=("TextProperty",), package=None, ue5=0):
    """A cooked .uasset whose objects are of these classes: of Unreal 4 or, with the name of the package, of 5.1."""
    names = ["None", "Package", "Class"] + list(classes) + list(described)
    start = b"\xc1\x83\x2a\x9e" + b"\x00" * (16 if not package else 24 + 4 * ue5) + fs(package or "None") + \
        struct.pack("<I", 0x80000000)
    at = len(start) + 4 * 20
    name_table = b"".join(fs(n) + b"\x11\x22\x33\x44" for n in names)
    imports_at = at + len(name_table)
    imports = b"".join(struct.pack("<iiiiiii", 1, 0, 2, 0, -1, 3 + i, 0) for i in range(len(classes)))
    exports_at = imports_at + len(imports)
    exports = b"".join(struct.pack("<i", -i - 1) + b"\x00" * 100 for i in range(len(classes)))
    after = exports_at + len(exports)
    fields = [len(names), at, 0, 0, len(classes), exports_at, len(classes), imports_at, after] + [0] * 11
    data = start + struct.pack("<20i", *fields) + name_table + imports + exports + b"\x00" * 16
    size = data.index(fs(package)) - 4 if package else 0
    return data[:size] + struct.pack("<i", len(data)) + data[size + 4:] if package else data


def asset(path, classes, data, described=("TextProperty",)):
    return [(path + ".uasset", header(classes, described)), (path + ".uexp", data)]


# --- archives ---------------------------------------------------------------------------------------------------------

def pak_v9(files):
    body, entries = b"", []
    for name, data in files:
        rest = struct.pack("<qqI", len(data), len(data), 0) + hashlib.sha1(data).digest() + b"\x00" * 5
        entries.append(fs(name) + struct.pack("<q", len(body)) + rest)
        body += struct.pack("<q", 0) + rest + data
    idx = fs("../../../") + struct.pack("<i", len(entries)) + b"".join(entries)
    return body + idx + b"\x00" * 17 + struct.pack("<IIqq", 0x5A6F12E1, 9, len(body), len(idx)) + \
        hashlib.sha1(idx).digest() + b"\x00" * 161


def container(path, chunks, flags=8, method=b"Zlib", block=4096):
    """A .utoc with its .ucas. chunks: [(file name or None, kind of chunk, data)]."""
    whole, where, blocks, packed = b"", b"", b"", b""
    for _name, _kind, data in chunks:
        where += len(whole).to_bytes(5, "big") + len(data).to_bytes(5, "big")
        whole += data + b"\x00" * (-len(data) % block)
    for i in range(0, len(whole), block):
        piece = zlib.compress(whole[i:i + block]) if i // block % 2 else whole[i:i + block]  # some packed, some not
        blocks += len(packed).to_bytes(5, "little") + len(piece).to_bytes(3, "little") + block.to_bytes(3, "little")
        blocks += bytes((i // block % 2,))
        packed += piece
    strings = [n.rsplit("/", 1) for n, _, _ in chunks if n]
    folders = sorted({f for f, _ in strings})
    names = folders + [n for _, n in strings]
    none = 0xFFFFFFFF
    entries = [(none, 1 if folders else none, none, none)]
    for i, folder in enumerate(folders):
        files = [k for k, (f, _) in enumerate(strings) if f == folder]
        entries.append((i, none, i + 2 if i + 1 < len(folders) else none, files[0]))
    chunk_of = [k for k, c in enumerate(chunks) if c[0]]
    links = []
    for k, (folder, _) in enumerate(strings):
        later = [j for j in range(k + 1, len(strings)) if strings[j][0] == folder]
        links.append((len(folders) + k, later[0] if later else none, chunk_of[k]))
    index = fs("../../../") + struct.pack("<I", len(entries)) + b"".join(struct.pack("<4I", *e) for e in entries)
    index += struct.pack("<I", len(links)) + b"".join(struct.pack("<3I", *e) for e in links)
    index += struct.pack("<I", len(names)) + b"".join(fs(n) for n in names)
    head = b"-==--==--==--==-" + b"\x03\x00\x00\x00"
    head += struct.pack("<9I", 144, len(chunks), len(blocks) // 12, 12, 1, 32, block, len(index), 1)
    head = head.ljust(80, b"\x00") + bytes((flags,)) + b"\x00" * 3 + struct.pack("<IQ", 0, 1 << 40)
    ids = b"".join(struct.pack("<QHxB", i + 1, 0, kind) for i, (_, kind, _) in enumerate(chunks))
    with open(path, "wb") as f:
        f.write(head.ljust(144, b"\x00") + ids + where + blocks + method.ljust(32, b"\x00") + index)
    with open(path[:-5] + ".ucas", "wb") as f:
        f.write(packed)


def script_objects(classes):
    """The names of the engine's classes in the global container of Unreal 5: the identifier of the n-th is 1000 + n."""
    data = struct.pack("<II", len(classes), sum(map(len, classes))) + b"\x00" * (8 + 8 * len(classes))
    data += b"".join(struct.pack(">H", len(c)) for c in classes) + "".join(classes).encode("ascii")
    data += struct.pack("<i", len(classes))
    return data + b"".join(struct.pack("<IIQQQ", i, 0, 1000 + i, 0, 0) for i in range(len(classes)))


def package(class_number, data):
    """A package of Unreal 5 with one object."""
    return b"\x00" * 32 + struct.pack("<ii", 64, 136) + b"\x00" * 24 + \
        b"\x00" * 32 + struct.pack("<Q", 1000 + class_number) + b"\x00" * 32 + data


# --- a fake game ------------------------------------------------------------------------------------------------------

LINES = ["The gate is locked. Look for another way in.", "I have waited for you since the winter.",
         "Take this lamp and follow the river.", "Nobody has seen the captain today.",
         "You cannot carry anything else.", "Speak to the smith before you leave.",
         "The bridge will not hold much longer.", "Who left this letter here?"]
WORDS = ["New Game", "Continue", "Options", "Credits", "Back", "Inventory", "Leave the shop", "Buy", "Sell"]
BASE_INI = ("[Internationalization]\n+LocalizationPaths=%GAMEDIR%Content/Localization/Game\n"
            "[/Script/EngineSettings.GeneralProjectSettings]\nLocalizationPaths=no\n").encode("utf-8")


def game_files(lines=LINES):
    talk = b"".join(b"\x07\x00" * 3 + text(s, "Row_%d_Text" % i, "DT_Talk") for i, s in enumerate(lines))
    menu = b"".join(b"\x05\x00\x00" + text(s, empty=b"\x01\x00\x00\x00\x00" if i % 2 else b"\x00" * 4)
                    for i, s in enumerate(WORDS))
    files = [("Engine/Config/BaseGame.ini", BASE_INI),
             ("Engine/Content/Localization/Engine/Engine.locmeta", unreal_texts.build_locmeta("en", "Engine", 1))]
    files += asset("Proj/Content/Data/DT_Talk", ["DataTable"], talk)
    files += asset("Proj/Content/UI/Menu", ["WidgetBlueprintGeneratedClass", "TextBlock"], menu + b"\x04" +
                   code_text("Are you sure you want to quit?", "QUIT", "Menu") + code_text("Café is open now", "CAFE") +
                   fixed_text("Version of the demo") + text("hero_idle_01") + text("Text Block") + text("100"))
    files += asset("Proj/Content/Data/Names", ["StringTable"],
                   table("Names", [("SWORD", "Rusty sword"), ("ISLE", "Île of Mist"), ("EMPTY", "")]), ())
    files += asset("Proj/Content/Data/E_Door", ["UserDefinedEnum"], text("Open the door"))
    files += asset("Proj/Content/Art/T_Sign", ["Texture2D"], text("Never read this texture"))
    files += asset("Proj/Content/Developers/me/Try", ["DataTable"], text("Only for the developers"))
    files += asset("Engine/Content/Tools", ["DataTable"], text("A text of the engine"))
    files += asset("Proj/Content/L10N/fr/Data/DT_Talk", ["DataTable"], text("La porte est fermée.", "Row_0_Text",
                                                                          "DT_Talk"))
    return files


def create(folder, files, project_name="Proj"):
    paks = os.path.join(folder, project_name, "Content", "Paks")
    os.makedirs(paks)
    os.makedirs(os.path.join(folder, "Engine", "Binaries"))
    with open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb") as f:
        f.write(pak_v9(files))
    return paks


def snapshot(folder):
    return {os.path.relpath(os.path.join(r, f), folder): open(os.path.join(r, f), "rb").read()
            for r, _, files in os.walk(folder) for f in files}


def refused(folder):
    """(code, reason) of the refusal of a game."""
    try:
        adapter_unreal.find_sources(folder, silent)
    except adapter_unreal.UnrealError as e:
        return e.code, str(e)
    return None, ""


def test_reading():
    found, fixed = unreal_assets.texts(
        b"\x01\x02" + text("A line of text", "KEY", "Space") + text("Second") + fixed_text("Never changes") +
        text("Ünïcode", "K2", "Näme") + code_text("In the code", "K3", "N3"))
    check("texts: namespace, key and source, without a namespace, UTF-16, from the code of a Blueprint; those without "
          "a key apart", ("Space", "KEY", "A line of text") in found and ("", guid("Second"), "Second") in found
          and ("Näme", "K2", "Ünïcode") in found and ("N3", "K3", "In the code") in found and len(found) == 4
          and fixed == ["Never changes"])
    check("a table without a namespace whose keys are not identifiers of 32 digits",
          unreal_assets.texts(text("Good morning", "Row_1"))[0] == [("", "Row_1", "Good morning")])
    check("string table", unreal_assets.string_table(table("T", [("a", "One"), ("b", "Zwölf")]))
          == [("T", "a", "One"), ("T", "b", "Zwölf")] and not unreal_assets.string_table(b"\x02\x00\x00\x00" * 50))
    check("classes of the objects in a cooked asset, None if the header is not understood",
          unreal_assets.uasset_classes(header(["DataTable", "Actor"])) == {"DataTable", "Actor"}
          and all(unreal_assets.uasset_classes(header(["DataTable", "Actor"], package="/Game/Data/Items", ue5=i))
                  == {"DataTable", "Actor"} for i in (0, 1))  # (the names have "None" too: it is not the folder)
          and unreal_assets.uasset_classes(b"\x05\x00\x00\x00None\x00" + b"\xff" * 200) is None
          and unreal_assets.uasset_classes(b"") is None)
    data = text("A line of text", "KEY", "Space") + code_text("In the code", "K3", "N3") + table("T", [("a", "One")])
    for i in range(len(data)):  # cut or damaged anywhere: never an error
        unreal_assets.texts(data[:i])
        unreal_assets.string_table(data[:i])
        unreal_assets.texts(data[:i] + b"\xff\xff\xff\x7f" + data[i:])
        unreal_assets.uasset_classes(header(["DataTable"])[:3 * i])
        unreal_assets.uasset_classes(header(["DataTable"], package="/Game/Items", ue5=1)[:3 * i])
    check("damaged assets: no crash", True)
    yes = ["New Game", "Quit", "OK", "Go!", "You found {n} coins", "設定"]
    no = ["", "100", "hero_idle_01", "Text Block", "http://example.com/page", "PlayerController", "{0}", "a", "idle",
          "Lorem ipsum"]
    check("what looks like an identifier, a sample or a note is not a text",
          all(map(unreal_texts.is_text, yes)) and not any(map(unreal_texts.is_text, no)))
    # (the rule was checked on the .locres files that Unreal wrote for real games)
    check("hash of a source text: CRC-32 of its UTF-16 units in 4 bytes each",
          unreal_texts.source_hash("Aé") == zlib.crc32("Aé".encode("utf-32-le")))
    entries = [["N", "k1", "One"], ["", "k2", "Zwölf"], ["N", "k3", "One"]]
    info = adapter_unreal.read_locres(unreal_texts.build_locres(entries))
    check(".locres built: read back with the same keys, a string for each different text", info["version"] == 1
          and [(n, k, info["strings"][i][0]) for n, k, i in info["keys"]]
          == [("N", "k1", "One"), ("N", "k3", "One"), ("", "k2", "Zwölf")] and len(info["strings"]) == 2)
    check("folders of the translations from the settings (+, -, !, other sections, folders of the engine)",
          unreal_texts.localization_paths([BASE_INI.decode("utf-8")], "Proj") == ["Proj/Content/Localization/Game"]
          and unreal_texts.localization_paths([], "Proj") == ["Proj/Content/Localization/Game"]
          and unreal_texts.localization_paths([BASE_INI.decode("utf-8"), "[Internationalization]\n"
                                               "-LocalizationPaths=%GAMEDIR%Content/Localization/Game\n"
                                               "+LocalizationPaths=../../../Engine/Content/Localization/Engine\n"
                                               "+LocalizationPaths=%GAMEDIR%Content/Localization/Mine"], "Proj")
          == ["Proj/Content/Localization/Mine"]
          and unreal_texts.localization_paths([BASE_INI.decode("utf-8"), "[Internationalization]\n"
                                               "!LocalizationPaths=ClearArray"], "Proj") == [])


def test_game(base):
    folder = os.path.join(base, "game")
    paks = create(folder, game_files())
    before = snapshot(folder)
    lines = []
    sources, texts, culture = adapter_unreal.texts_to_translate(folder, lines.append)
    expected = set(LINES + WORDS + ["Are you sure you want to quit?", "Café is open now", "Rusty sword", "Île of Mist"])
    check("texts of the assets: tables, widgets, Blueprint code, string tables; not the enumerations, images, "
          "developers' folders, engine, other languages", set(texts) == expected and culture == "en")
    name = "Proj/Content/Localization/Game/en/Game.locres"
    check("in the form of a .locres that the game does not have", [x[1] for x in sources] == [name]
          and sources[0][0].data["left"] == {"fixed": 1, "names": 1, "plain": 0}
          and unreal_texts.reason(sources) == unreal_texts.REASON_FROM_ASSETS_LEFT % 1)
    real_scan = unreal_texts.scan
    unreal_texts.scan = None  # the second time nothing is read again
    try:
        n = adapter_unreal.install(folder, "it", "test", {s: "[IT] " + s for s in texts}, silent)
    finally:
        unreal_texts.scan = real_scan
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    meta = "Proj/Content/Localization/Game/Game.locmeta"
    info = adapter_unreal.read_locres(pak.read_file(name))
    shown = {(ns, k): info["strings"][i][0] for ns, k, i in info["keys"]}
    check("translated with a .locres and its .locmeta in the patch pak", n == len(texts)
          and set(pak.entries) == {name, meta} and adapter_unreal.native_culture(pak.read_file(meta)) == "en"
          and shown[("DT_Talk", "Row_0_Text")] == "[IT] " + LINES[0] and shown[("Names", "SWORD")] == "[IT] Rusty sword"
          and shown[("Menu", "QUIT")] == "[IT] Are you sure you want to quit?"
          and shown[("", guid("Continue"))] == "[IT] Continue")
    state = []
    adapter_unreal.state(folder, state.append)
    check("state: intact, not updated", any(x.strip().startswith("OK") for x in state)
          and not any("has been updated" in x for x in state))
    after = snapshot(folder)
    adapter_unreal.install(folder, "it", "test", {s: "[IT] " + s for s in texts}, silent)
    check("reapplied: the same pak", {k: v for k, v in snapshot(folder).items() if k.endswith(".pak")}
          == {k: v for k, v in after.items() if k.endswith(".pak")})

    # an update of the game: noticed, and only the new text is missing from the translation memory
    with open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb") as f:
        f.write(pak_v9(game_files(LINES + ["A new day begins in the valley."])))
    state = []
    adapter_unreal.state(folder, state.append)
    check("game updated: reported, the new texts are read", any("has been updated" in x for x in state)
          and set(adapter_unreal.texts_to_translate(folder, silent)[1]) - set(texts)
          == {"A new day begins in the valley."})
    with open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb") as f:
        f.write(before[os.path.join("Proj", "Content", "Paks", "Proj-WindowsNoEditor.pak")])
    adapter_unreal.uninstall(folder, silent)
    check("restored: the folder is identical to before", snapshot(folder) == before)

    interruption.request_stop()
    unreal_texts.FORMAT += 1  # so that the saved texts do not count
    try:
        adapter_unreal.find_sources(folder, silent)
        stopped = False
    except interruption.Interrupted:
        stopped = True
    finally:
        interruption.reset()
        unreal_texts.FORMAT -= 1
    check("the reading can be interrupted, and leaves nothing in the game", stopped and snapshot(folder) == before)


def test_whole(base):
    """The whole path of the window: Analyze and translate, Check, the outcome."""
    folder = os.path.join(base, "whole")
    paks = create(folder, game_files())
    before = snapshot(folder)
    outcome, lines = {"results": []}, []
    path, _ = automatic._prepare_unreal(folder, None, "auto", "it", outcome, lines.append)
    done = automatic.unreal_full(path, lines.append, backend="fake", outcome=outcome)
    e = outcome.get("outcome")
    check("Analyze and translate: OK, with what stays in the original language", done and e.code == "OK"
          and e.reason == unreal_texts.REASON_FROM_ASSETS_LEFT % 1 and os.listdir(paks) != ["Proj-WindowsNoEditor.pak"])
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    log_file = os.path.join(base, "appdata", "Proj", "Saved", "Logs", "Proj.log")
    os.makedirs(os.path.dirname(log_file))
    with open(log_file, "w") as f:
        f.write("LogPakFile: Display: Mounting pak file ../../../Proj/Content/Paks/%s.\nLogTextLocalizationManager: "
                "Overriding language with configuration option (en).\n" % adapter_unreal.pak_name("it"))
    os.utime(log_file, (time.time() + 60, time.time() + 60))
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    nothing = checks.check(path, apply=False, log=silent, events=[])
    with open(log_file, "a") as f:
        f.write("LogTextLocalizationManager: Overriding language with configuration option (fr).\n")
    os.utime(log_file, (time.time() + 120, time.time() + 120))
    other = [p.code for p in checks.check(path, apply=False, log=silent, events=[])]
    check("Check: nothing to report; the game played in another language is noticed (source language chosen as "
          "Automatic)", nothing == [] and other == ["UNREAL_LANGUAGE"] and profile["source_language"] == "auto")
    with open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb") as f:
        f.write(pak_v9(game_files(LINES + ["A new day begins in the valley."])))
    updated = [p.code for p in checks.check(path, apply=False, log=silent, events=[])]
    with open(os.path.join(paks, "Proj-WindowsNoEditor.pak"), "wb") as f:
        f.write(before[os.path.join("Proj", "Content", "Paks", "Proj-WindowsNoEditor.pak")])
    check("Check: an update of the game is noticed", "UPDATED" in updated)
    adapter_unreal.uninstall(folder, silent)
    check("Restore originals: identical", snapshot(folder) == before)


def test_little(base):
    """Games with almost empty .locres files, with their own settings, or that keep their texts in another way."""
    target = "Proj/Content/Localization/Game/"
    empty = [(target + "Game.locmeta", unreal_texts.build_locmeta("en", "Game", 0)),
             (target + "en/Game.locres", unreal_texts.build_locres([])),
             ("Proj/Content/Localization/Other/en/Other.locres", unreal_texts.build_locres([]))]
    folder = os.path.join(base, "empty")
    paks = create(folder, game_files() + empty)
    sources, texts, _ = adapter_unreal.texts_to_translate(folder, silent)
    adapter_unreal.install(folder, "it", "test", {s: "[IT] " + s for s in texts}, silent)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    manifest = adapter_unreal.read_manifest(folder)
    check("empty .locres: filled with the texts of the assets, with the game's own .locmeta",
          list(pak.entries) == [target + "en/Game.locres"] and len(texts) > 15
          and adapter_unreal.current_sources(folder, manifest) == manifest["sources"])

    folder = os.path.join(base, "leftover")
    left = [(target + "Game.locmeta", unreal_texts.build_locmeta("en", "Game", 0)),
            (target + "en/Game.locres", unreal_texts.build_locres([("Names", "SWORD", "Rusty sword"),
                                                                   ("Old", "x", "Old text")])),
            ("Proj/Config/DefaultGame.ini", b"[Internationalization]\r\n"
                                            b"+LocalizationPaths=%GAMEDIR%Content/Localization/Extra\r\n")]
    create(folder, game_files() + left)
    sources = adapter_unreal.find_sources(folder, silent)
    keys = {k[:2] for k in adapter_unreal.read_locres(sources[-1][0].read_file(sources[-1][1]))["keys"]}
    check("a .locres with few texts: kept, the texts of the assets go into another folder of the game's settings "
          "without repeating its keys", [x[1] for x in sources] == [target + "en/Game.locres",
                                                                    "Proj/Content/Localization/Extra/en/Extra.locres"]
          and ("Names", "SWORD") not in keys and ("Names", "ISLE") in keys)

    folder = os.path.join(base, "official-english")
    lines = ["\u6751\u306e\u9580\u306f\u9589\u307e\u3063\u3066\u3044\u308b\u3002%d" % i for i in range(3)]
    create(folder, game_files() + [
        (target + "Game.locmeta", unreal_texts.build_locmeta("ja", "Game", 0)),
        (target + "ja/Game.locres", unreal_texts.build_locres([("Talk", str(i), s) for i, s in enumerate(lines)])),
        (target + "en/Game.locres", unreal_texts.build_locres([("Talk", str(i), s) for i, s in enumerate(LINES)]))])
    check("a Japanese game with few texts and an official English: the English file is never replaced",
          [x[1] for x in adapter_unreal.find_sources(folder, silent)] == [target + "ja/Game.locres"])

    folder = os.path.join(base, "small")
    few = [(target + "en/Game.locres", unreal_texts.build_locres([("", str(i), s) for i, s in enumerate(LINES)]))]
    create(folder, few + asset("Proj/Content/Data/DT", ["DataTable"], text("Just this one here")))
    check("a small game with its .locres: only that one", [x[1] for x in adapter_unreal.find_sources(folder, silent)]
          == [target + "en/Game.locres"])

    folder = os.path.join(base, "nowhere")
    create(folder, game_files() + [("Proj/Config/DefaultGame.ini",
                                    b"[Internationalization]\n!LocalizationPaths=ClearArray\n")])
    check("no folder for the translations in the settings: refused",
          refused(folder) == ("NOT_SUPPORTED", unreal_texts.REASON_NO_PATH))

    folder = os.path.join(base, "plain")
    plain = b"".join(fs("This is the sentence number %d of the story." % i) + b"\x00" * 4 for i in range(60))
    create(folder, game_files() + asset("Proj/Content/Story", ["StoryAsset"], plain))
    before = snapshot(folder)
    outcome = {"results": []}
    path, _ = automatic._prepare_unreal(folder, None, "auto", "it", outcome, silent)
    check("texts kept as plain strings: not supported, with the reason, no profile and nothing written",
          path is None and outcome["outcome"].code == "NOT_SUPPORTED"
          and outcome["outcome"].reason == unreal_texts.REASON_PLAIN and snapshot(folder) == before)

    folder = os.path.join(base, "half-plain")
    lines = ["The keeper of tower %d asks what the river took." % i for i in range(40)]
    create(folder, game_files(lines) + asset("Proj/Content/Story", ["StoryAsset"], plain))
    e = translate(folder)
    check("more sentences as plain strings than those translated: translated in part, with the reason (%s)" % e.code,
          e.written and e.code == "PARTIAL" and e.reason == automatic.LEFT_IN["plain"])

    folder = os.path.join(base, "patched")
    paks = create(folder, game_files())
    with open(os.path.join(paks, "Proj-WindowsNoEditor_0_P.pak"), "wb") as f:
        f.write(pak_v9(asset("Proj/Content/Data/DT_Talk", ["DataTable"],
                             text("The gate is open now.", "Row_0_Text", "DT_Talk"))))
    texts = adapter_unreal.texts_to_translate(folder, silent)[1]
    check("official patch pak: its version of a text takes the place of the older one",
          "The gate is open now." in texts and LINES[0] not in texts and LINES[1] in texts)

    folder = os.path.join(base, "signed")
    paks = create(folder, game_files())
    with open(os.path.join(paks, "Proj-WindowsNoEditor.sig"), "wb") as f:
        f.write(b"signature")
    outcome, lines = {"results": []}, []
    path, _ = automatic._prepare_unreal(folder, None, "auto", "it", outcome, lines.append)
    check("signed paks: refused before reading the game's data", path is None and "signed" in outcome["outcome"].reason
          and outcome["outcome"].code == "NOT_SUPPORTED" and not any("looking for the texts" in x for x in lines))

    folder = os.path.join(base, "none")
    create(folder, asset("Proj/Content/Data/DT", ["DataTable"], text("Just this one here")))
    check("almost no texts: refused", refused(folder) == ("NOT_SUPPORTED", unreal_texts.REASON_NO_TEXTS))

    folder = os.path.join(base, "languages")
    create(folder, game_files() + asset("Proj/Content/L10N/it/StringTables/ST_Talk", ["StringTable"], b"") +
           asset("Proj/Content/L10N/de/Voices/V_Talk", ["Voices"], b""))
    check("languages of a game with its own version of the assets with the texts",
          language_unreal.game_languages(folder) == ({"it"}, "Proj"))


def translate(folder):
    """Analyze and translate with the test translator: its Outcome."""
    outcome = {"results": []}
    path, _ = automatic._prepare_unreal(folder, automatic.find_profile(folder), "auto", "it", outcome, silent)
    if path:
        automatic.unreal_full(path, silent, backend="fake", outcome=outcome)
    return outcome["outcome"]


def test_small(base):
    """Games with a small .locres: the other texts are added to it or, when that is not possible, the player knows."""
    target = "Proj/Content/Localization/Game/"
    name = target + "en/Game.locres"
    menu = [("Menu", "M%d" % i, "Menu entry number %d" % i) for i in range(5)]
    small = [(target + "Game.locmeta", unreal_texts.build_locmeta("en", "Game", 0)),
             (name, unreal_texts.build_locres([e + (0x1234 + i,) for i, e in enumerate(menu)]))]
    folder = os.path.join(base, "small-and-assets")
    paks = create(folder, game_files() + small)
    before = snapshot(folder)
    e = translate(folder)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    info = adapter_unreal.read_locres(pak.read_file(name))
    hashes = {k[:2]: h for k, h in zip(info["keys"], info["hashes"])}
    shown = {k[:2]: info["strings"][k[2]][0] for k in info["keys"]}
    manifest = adapter_unreal.read_manifest(folder)
    check("small .locres in the only folder of the texts: the same file with its texts (and their hashes) and those of "
          "the assets", e.code == "OK" and list(pak.entries) == [name]
          and all(hashes[k[:2]] == 0x1234 + i for i, k in enumerate(menu))
          and hashes[("DT_Talk", "Row_0_Text")] == unreal_texts.source_hash(LINES[0])
          and all("Menu entry" in shown[k[:2]] and shown[k[:2]] != k[2] for k in menu)
          and shown[("DT_Talk", "Row_0_Text")] != LINES[0] and e.translated_items > 5 + len(LINES)
          and adapter_unreal.current_sources(folder, manifest) == manifest["sources"])
    adapter_unreal.uninstall(folder, silent)
    check("small .locres: restored", snapshot(folder) == before)

    folder = os.path.join(base, "small-regions")
    paks = create(folder, game_files() + small[:1] + [(name.replace("/en/", "/%s/" % c), small[1][1])
                                                     for c in ("en-US", "en-GB")])
    translate(folder)
    pak = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    check("small .locres for two regions with the same texts: both filled", len(pak.entries) == 2
          and len({pak.read_file(n) for n in pak.entries}) == 1)

    story = b"".join(fs("This is the sentence number %d of the story." % i) + b"\x00" * 4 for i in range(60))
    plain = asset("Proj/Content/Story", ["StoryAsset"], story)
    folder = os.path.join(base, "small-plain")
    create(folder, small + plain)
    e = translate(folder)
    check("small .locres and the story in plain strings: translated in part, with the reason", e.code == "PARTIAL"
          and e.written and e.translated_items == 5 and e.reason == automatic.LEFT_IN["plain"])
    folder = os.path.join(base, "small-complete")
    many = [("Menu", "M%d" % i, "Menu entry number %d" % i) for i in range(80)]
    create(folder, small[:1] + [(name, unreal_texts.build_locres(many))] + plain)
    e = translate(folder)
    check("more texts in the .locres than plain strings (notes): a plain OK", e.code == "OK" and e.extra == {})

    folder = os.path.join(base, "small-nowhere")
    create(folder, game_files() + small + [("Proj/Config/DefaultGame.ini",
                                            b"[Internationalization]\n!LocalizationPaths=ClearArray\n")])
    e = translate(folder)
    check("small .locres and no folder for the other texts in the settings: translated in part, with the reason",
          e.code == "PARTIAL" and e.translated_items == 5 and e.reason == automatic.LEFT_IN["plain"])

    folder = os.path.join(base, "small-encrypted")
    paks = create(folder, small)
    data = bytearray(pak_v9(game_files()))
    data[data.rfind(b"\xe1\x12\x6f\x5a") - 1] = 1  # its index is encrypted
    with open(os.path.join(paks, "pakchunk1-WindowsNoEditor.pak"), "wb") as f:
        f.write(data)
    first, second = translate(folder), translate(folder)  # (the second time what was read is not read again)
    check("few texts and an archive that cannot be read: translated in part, with the reason, every time",
          [(x.code, x.translated_items, x.reason) for x in (first, second)]
          == [("PARTIAL", 5, automatic.LEFT_IN["files"])] * 2)
    os.remove(os.path.join(paks, "pakchunk1-WindowsNoEditor.pak"))
    e = translate(folder)
    check("a game that really has few texts: a plain OK", e.code == "OK" and e.extra == {})


def test_iostore(base):
    folder = os.path.join(base, "iostore")
    paks = create(folder, [("Engine/Config/BaseGame.ini", BASE_INI)])
    classes = ["DataTable", "Texture2D", "StringTable", "UserDefinedEnum"]
    container(os.path.join(paks, "global.utoc"), [(None, 5, script_objects(classes))], flags=0)
    talk = b"".join(text(s, "Row_%d" % i, "DT_Talk") for i, s in enumerate(LINES + WORDS))
    chunks = [("Proj/Content/Data/DT_Talk.uasset", 1, package(0, b"\x00" * 9000 + talk)),
              ("Proj/Content/Data/Names.uasset", 1, package(2, table("Names", [("SWORD", "Rusty sword")]))),
              ("Proj/Content/Data/E_Door.uasset", 1, package(3, text("Open the door"))),
              ("Proj/Content/Art/T_Sign.uasset", 1, package(1, text("Never read this texture"))),
              ("Proj/Content/Data/DT_Talk.ubulk", 2, b"bulk data")]
    path = os.path.join(paks, "Proj-Windows.utoc")
    container(path, chunks)
    with unreal_iostore.Container(path) as c:
        check("IoStore container: names, packed and unpacked blocks", set(c.names) == {n for n, _, _ in chunks}
              and all(c.read(n) == d for n, _, d in chunks) and c.read_chunk(0, 100) == chunks[0][2][:100])
    before = snapshot(folder)
    _, texts, _ = adapter_unreal.texts_to_translate(folder, silent)
    n = adapter_unreal.install(folder, "it", "test", {s: "[IT] " + s for s in texts}, silent)
    check("Unreal 5 with IoStore: the texts of the containers, translated in a patch pak",
          set(texts) == set(LINES + WORDS + ["Rusty sword"]) and n == len(texts))
    adapter_unreal.uninstall(folder, silent)
    check("IoStore: restored", snapshot(folder) == before)

    with open(path, "rb") as f:
        good = f.read()
    for i in list(range(0, 200, 7)) + list(range(200, len(good), 31)):  # cut or damaged: an error said clearly
        for bad in (good[:i], good[:i] + b"\xff\xff\xff\xff" + good[i + 4:]):
            with open(path, "wb") as f:
                f.write(bad)
            try:
                with unreal_iostore.Container(path) as c:
                    for name in c.names:
                        c.read(name)
            except (unreal_iostore.IoStoreError, OSError):
                pass
    check("damaged container: only errors that the program expects", True)
    at = good.rfind(struct.pack("<3I", 6, 0xFFFFFFFF, 4))  # the last file of the list (its name comes after 2 folders)
    said = []
    for bad in (good[:at + 4] + struct.pack("<I", 4) + good[at + 8:],  # the file after it is itself
                good[:36] + struct.pack("<II", 0xFFFFFFFF, 0) + good[44:]):  # billions of methods without a name
        with open(path, "wb") as f:
            f.write(bad)
        try:
            unreal_iostore.Container(path)
        except unreal_iostore.IoStoreError as e:
            said.append(str(e))
    check("damaged container that would never end: refused at once (%r)" % said, at > 0 and len(said) == 2)
    container(path, chunks, flags=8 | 2)
    code, reason = refused(folder)
    try:
        unreal_iostore.Container(path)
        protected = False
    except unreal_iostore.IoStoreError as e:
        protected = e.code == "NOT_SUPPORTED" and "encrypted" in str(e)
    check("encrypted container: not opened, game refused", protected and code == "NOT_SUPPORTED")
    saved = unreal_texts._saved(folder)
    if os.path.exists(saved):
        os.remove(saved)
    container(path, chunks, method=b"LZ4")
    code, reason = refused(folder)
    check("a compression that is not supported: the reason is that one, and nothing is saved (%s)" % reason,
          code == "NOT_SUPPORTED" and "LZ4" in reason and not os.path.exists(unreal_texts._saved(folder)))


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    adapter_unreal.game_open = lambda c: False
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = None
    test_reading()
    test_game(base)
    test_whole(base)
    test_little(base)
    test_small(base)
    test_iostore(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
