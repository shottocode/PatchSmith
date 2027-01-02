"""Tests of the Unity adapter with a fake game and fake packages (no downloads, no real game).

Usage: python -I test/test_unity.py <empty_temp_folder>
"""
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_unity, components, project, unity_objects, unity_texts  # noqa: E402
import fake_unity as fake  # noqa: E402

OUTCOMES = []
NAME = "unity-test-game"


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def create_game(folder, conflict=None):
    os.makedirs(os.path.join(folder, "Game_Data", "Managed"))
    pe = bytearray(512)
    pe[0:2] = b"MZ"
    struct.pack_into("<I", pe, 0x3C, 0x80)
    pe[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<H", pe, 0x84, 0x8664)
    open(os.path.join(folder, "Game.exe"), "wb").write(bytes(pe))
    open(os.path.join(folder, "UnityPlayer.dll"), "wb").write(b"fake")
    open(os.path.join(folder, "Game_Data", "globalgamemanagers"), "wb").write(b"\x00" * 48 + b"6000.3.12f1\x00")
    sentences = ["Start a new game", "Welcome to the old mine. Collect all the gems!", "Press any key to continue",
             "The door is locked. Find the key first.", "Settings and options"]
    code = b"".join(f.encode("utf-16-le") + b"\x00\x00" for f in sentences)
    open(os.path.join(folder, "Game_Data", "Managed", "Assembly-CSharp.dll"), "wb").write(b"MZ" + code)
    if conflict:
        open(os.path.join(folder, conflict), "wb").write(b"other loader")


def create_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, content in entries.items():
            z.writestr(name, content)
    data = open(path, "rb").read()
    return {"url": "file://unused", "file": os.path.basename(path), "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "version": "test", "license": "-"}


def prepare_components(folder):
    components.FOLDER = folder
    os.makedirs(folder, exist_ok=True)
    components.CATALOG = {
        "bepinex5_x64": create_zip(os.path.join(folder, "bep.zip"), {
            "winhttp.dll": b"proxy", "doorstop_config.ini": b"[General]\r\nenabled=true\r\n",
            ".doorstop_version": b"4.5.0", "changelog.txt": b"log",
            "BepInEx/core/BepInEx.dll": b"core", "BepInEx/core/BepInEx.Preloader.dll": b"pre"}),
        "xunity_bepinex5": create_zip(os.path.join(folder, "xu.zip"), {
            "BepInEx/core/XUnity.Common.dll": b"common",
            "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.BepInEx.dll": b"plugin",
            "BepInEx/plugins/XUnity.AutoTranslator/Translators/GoogleTranslate.dll": b"google"}),
        # BepInEx 6 for IL2CPP brings its .NET (dotnet/, with subfolders too)
        "bepinex6_il2cpp_x64": create_zip(os.path.join(folder, "bep6.zip"), {
            "winhttp.dll": b"proxy", "doorstop_config.ini": b"[General]\r\nenabled = true\r\n",
            ".doorstop_version": b"4.4.0", "changelog.txt": b"log",
            "BepInEx/core/BepInEx.Core.dll": b"core", "BepInEx/core/BepInEx.Unity.IL2CPP.dll": b"il2cpp",
            "dotnet/coreclr.dll": b"clr", "dotnet/System.Private.CoreLib.dll": b"corelib",
            "dotnet/runtimes/win/lib/native.dll": b"native"}),
        "xunity_bepinex6_il2cpp": create_zip(os.path.join(folder, "xu6.zip"), {
            "BepInEx/core/XUnity.Common.dll": b"common",
            "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.BepInEx-IL2CPP.dll": b"plugin",
            "BepInEx/plugins/XUnity.ResourceRedirector/XUnity.ResourceRedirector.BepInEx-IL2CPP.dll": b"redirector"}),
    }


def create_il2cpp_game(folder, x86=False):
    """Fake Unity IL2CPP game: GameAssembly.dll and the metadata instead of the Managed folder."""
    create_game(folder)
    shutil.rmtree(os.path.join(folder, "Game_Data", "Managed"))
    os.makedirs(os.path.join(folder, "Game_Data", "il2cpp_data", "Metadata"))
    open(os.path.join(folder, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), "wb").write(
        b"\xaf\x1b\xb1\xfa" + b"\x00" * 64)
    open(os.path.join(folder, "GameAssembly.dll"), "wb").write(b"MZ fake")
    if x86:
        with open(os.path.join(folder, "Game.exe"), "r+b") as f:
            f.seek(0x84)
            f.write(struct.pack("<H", 0x14C))


def fingerprints(folder):
    return {os.path.relpath(os.path.join(r, n), folder): hashlib.sha256(open(os.path.join(r, n), "rb").read())
            .hexdigest() for r, _, files in os.walk(folder) for n in files}


def test_il2cpp(base):
    """64-bit IL2CPP game: BepInEx 6 with its .NET (dotnet/) and XUnity for IL2CPP; the plugin of PatchSmith's
    translator compiled against them; the uninstall leaves the folder as before, also with what BepInEx 6 generates at
    the first start (interop/, unity-libs/)."""
    game = os.path.join(base, "il2cpp-game")
    create_il2cpp_game(game)
    before, files_before = sorted(os.listdir(game)), fingerprints(game)
    lines = []
    adapter_unity.install(game, "en", "it", NAME + "-il2cpp", lines.append)
    m = adapter_unity.read_manifest(game)
    check("IL2CPP: BepInEx 6 with dotnet/ (subfolders too) and XUnity for IL2CPP installed, in the manifest",
          all(os.path.exists(os.path.join(game, *p.split("/"))) for p in (
              "winhttp.dll", "BepInEx/core/BepInEx.Unity.IL2CPP.dll", "dotnet/runtimes/win/lib/native.dll",
              "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.BepInEx-IL2CPP.dll"))
          and m and set(m["components"]) == {"bepinex6_il2cpp_x64", "xunity_bepinex6_il2cpp"}
          and m["created_folders"] == ["BepInEx", "dotnet"] and len(m["file"]) == 11)
    with open(os.path.join(game, *adapter_unity.CONFIG_BEPINEX.split("/")), encoding="utf-8") as f:
        bepinex_cfg = f.read()
    check("IL2CPP: no BepInEx 5 start setting (MonoBehaviour), Unity's log on, first start explained",
          "MonoBehaviour" not in bepinex_cfg and "WriteUnityLog = true" in bepinex_cfg
          and not adapter_unity.bepinex_entrypoint(game, None, force=True)
          and any("first start" in r for r in lines))

    commands = []

    class Done:
        returncode, stdout = 0, b""

    def run(command, **_):
        commands.append(command)
        out = next(c[5:] for c in command if c.startswith("-out:"))
        open(out, "wb").write(b"MZ plugin")
        return Done()

    real_run, real_csc = adapter_unity.subprocess.run, adapter_unity._csc
    adapter_unity.subprocess.run, adapter_unity._csc = run, lambda: "csc.exe"
    try:
        adapter_unity._compile_plugin(game, adapter_unity.analyze(game))
    finally:
        adapter_unity.subprocess.run, adapter_unity._csc = real_run, real_csc
    command = commands[0] if commands else []
    check("IL2CPP: the plugin is compiled with -define:IL2CPP against BepInEx 6 and its .NET",
          "-define:IL2CPP" in command and any(c.endswith(os.path.join("dotnet", "System.Private.CoreLib.dll"))
                                               for c in command)
          and any(c.endswith("BepInEx.Unity.IL2CPP.dll") for c in command)
          and not any("Managed" in c for c in command)
          and os.path.exists(os.path.join(game, *adapter_unity.SERVICE_PLUGIN.split("/"))))

    # installed by an earlier version and never prepared: a newer BepInEx replaces it, but not without internet
    entry, installed = components.CATALOG["bepinex6_il2cpp_x64"], fingerprints(game)
    components.CATALOG["bepinex6_il2cpp_x64"] = dict(entry, version="newer", file="newer.zip", url="file:///missing/x")
    lines = []
    try:
        renew = adapter_unity.to_renew(game, adapter_unity.read_manifest(game), adapter_unity.analyze(game))
        adapter_unity.install(game, "en", "it", NAME + "-il2cpp", lines.append)
        kept = {k: v for k, v in fingerprints(game).items() if k.endswith(".dll")}
    except components.ComponentError as e:
        kept = str(e)
    finally:
        components.CATALOG["bepinex6_il2cpp_x64"] = entry
    check("IL2CPP: the newer BepInEx can't be downloaded: said, the one in the game stays and is updated as before",
          renew and kept == {k: v for k, v in installed.items() if k.endswith(".dll")}
          and any("can't be downloaded now" in r for r in lines) and any("Already installed" in r for r in lines))

    # the first start: BepInEx 6 generates the interop assemblies and downloads Unity's libraries
    for rel in ("BepInEx/interop/Assembly-CSharp.dll", "BepInEx/unity-libs/UnityEngine.dll", "BepInEx/cache/x.dat",
                "BepInEx/LogOutput.log"):
        os.makedirs(os.path.dirname(os.path.join(game, *rel.split("/"))), exist_ok=True)
        open(os.path.join(game, *rel.split("/")), "wb").write(b"generated")
    adapter_unity.uninstall(game, NAME + "-il2cpp", silent)
    check("IL2CPP: the uninstall leaves the folder as before (dotnet/ and what BepInEx generated removed)",
          sorted(os.listdir(game)) == before and fingerprints(game) == files_before)

    other = os.path.join(base, "il2cpp-dotnet")
    create_il2cpp_game(other)
    os.makedirs(os.path.join(other, "dotnet"))
    try:
        adapter_unity.install(other, "en", "it", NAME + "-il2cpp", silent)
        refused = False
    except adapter_unity.UnityError as e:
        refused = "dotnet" in str(e)
    check("IL2CPP: a dotnet folder already in the game -> nothing installed",
          refused and not adapter_unity.manifest_present(other) and not os.path.exists(os.path.join(other, "BepInEx")))
    x86 = os.path.join(base, "il2cpp-x86")
    create_il2cpp_game(x86, x86=True)
    try:
        adapter_unity.install(x86, "en", "it", NAME + "-il2cpp", silent)
        code = None
    except adapter_unity.UnityError as e:
        code = e.code if "32-bit" in str(e) else None
    check("IL2CPP 32-bit: not supported, said, nothing installed",
          code == "NOT_SUPPORTED" and not adapter_unity.manifest_present(x86))

    # installed by an earlier PatchSmith with a BepInEx 6 that could not start in this game (Unity too new for it, no
    # interop/): replaced by today's, the translations stay; one that works, or a folder with other mods: not touched
    entry = components.CATALOG["bepinex6_il2cpp_x64"]
    results = {}
    for name in ("never-started", "works", "file-missing", "other-mods"):
        folder = os.path.join(base, "il2cpp-old-" + name)
        create_il2cpp_game(folder)
        clean = fingerprints(folder)
        today = entry["version"]
        entry["version"] = "0.9"
        try:
            adapter_unity.install(folder, "en", "it", NAME + "-old-" + name, silent)
        finally:
            entry["version"] = today
        extra = {"BepInEx/Translation/it/Text/_AutoGeneratedTranslations.txt": b"Play=Gioca\n"}
        if name != "never-started":
            extra["BepInEx/interop/Assembly-CSharp.dll"] = b"generated"
        if name == "other-mods":
            extra["BepInEx/plugins/Other/Other.dll"] = b"mod"
        for rel, content in extra.items():
            os.makedirs(os.path.dirname(os.path.join(folder, *rel.split("/"))), exist_ok=True)
            open(os.path.join(folder, *rel.split("/")), "wb").write(content)
        if name in ("file-missing", "other-mods"):
            os.remove(os.path.join(folder, "BepInEx", "core", "BepInEx.Core.dll"))
        adapter_unity.install(folder, "en", "it", NAME + "-old-" + name, silent)
        m = adapter_unity.read_manifest(folder)
        translations = os.path.join(folder, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
        results[name] = (m["components"]["bepinex6_il2cpp_x64"], open(translations, "rb").read() == b"Play=Gioca\n",
                         os.path.exists(os.path.join(folder, "BepInEx", "core", "BepInEx.Core.dll")),
                         os.path.exists(os.path.join(folder, "BepInEx", "interop", "Assembly-CSharp.dll")))
        if name != "other-mods":
            adapter_unity.uninstall(folder, NAME + "-old-" + name, silent)
            results[name] += (fingerprints(folder) == clean,)
    check("IL2CPP, older BepInEx 6 that never started or lost a file: replaced by today's, translations kept, restore "
          "identical (%s)" % results,
          results["never-started"] == (entry["version"], True, True, False, True)
          and results["file-missing"] == (entry["version"], True, True, False, True))
    check("IL2CPP, older BepInEx 6 that works: left as it is; with other mods in it: not removed",
          results["works"] == ("0.9", True, True, True, True) and results["other-mods"] == ("0.9", True, True, True))

    # the one in the game stays if today's could not take its place: a file changed by hand (it is not removed), or
    # today's BepInEx is not on the PC and there is no internet
    results = {}
    for name in ("changed-by-hand", "offline"):
        folder = os.path.join(base, "il2cpp-old-" + name)
        create_il2cpp_game(folder)
        today = entry["version"], entry["sha256"]
        entry["version"] = "0.9"
        adapter_unity.install(folder, "en", "it", NAME + "-old-" + name, silent)
        entry["version"] = today[0]
        if name == "offline":
            entry["sha256"] = "0" * 64
        else:
            with open(os.path.join(folder, "doorstop_config.ini"), "ab") as f:
                f.write(b"redirect_output_log = true\r\n")
        try:
            ready = adapter_unity.install(folder, "en", "it", NAME + "-old-" + name, silent)
        except (adapter_unity.UnityError, components.ComponentError) as e:
            ready = str(e)
        finally:
            entry["sha256"] = today[1]
        results[name] = ready, os.path.exists(os.path.join(folder, "BepInEx", "core", "BepInEx.Core.dll"))
    check("IL2CPP, older BepInEx 6 that can't be replaced: the translation stays in the game (%s)" % results,
          set(results.values()) == {("en", True)})

    # metadata that BepInEx 6 cannot read (Unity 6.5.1+, version 107; encrypted): it would install but could not
    # start in the game, so nothing is installed and the reason is said
    entry = components.CATALOG["bepinex6_il2cpp_x64"]
    entry["metadata"] = (23, 106)
    try:
        refused = []
        for name, head, words in (("il2cpp-107", b"\xaf\x1b\xb1\xfa" + struct.pack("<i", 107), "version 107"),
                                  ("il2cpp-encrypted", b"\x12\x34\x56\x78" + struct.pack("<i", 31), "encrypted")):
            folder = os.path.join(base, name)
            create_il2cpp_game(folder)
            open(os.path.join(folder, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), "wb").write(
                head + b"\x00" * 64)
            try:
                adapter_unity.install(folder, "en", "it", NAME + "-il2cpp", silent)
            except adapter_unity.UnityError as e:
                refused.append(e.code == "NOT_SUPPORTED" and words in str(e) and "BepInEx 6" in str(e)
                               and not adapter_unity.manifest_present(folder)
                               and not os.path.exists(os.path.join(folder, "BepInEx")))
        check("IL2CPP with metadata BepInEx 6 cannot read (version 107, encrypted): nothing installed, the reason said",
              refused == [True, True])
    finally:
        entry.pop("metadata")


def config(folder):
    return open(os.path.join(folder, "BepInEx", "config", "AutoTranslatorConfig.ini"), encoding="utf-8").read()


def test_bundle_extraction(game):
    """extract_texts with the pieces of today's Unity games (fake bundles, see fake_unity.py)."""
    create_game(game)
    data = os.path.join(game, "Game_Data")
    managed = os.path.join(data, "Managed")

    def write(rel, byte):
        p = os.path.join(data, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(byte)
    # game code in a module of its own (like SunHaven.Core.dll) and a third-party library (not game texts)
    write("Managed/Game.Core.dll", fake.dll(["Harvest the golden wheat before winter", "Talk to the mayor"]))
    write("Managed/Newtonsoft.Json.dll", fake.dll(["Unexpected end when reading the JSON document"]))
    # compressed data.unity3d (LZ4 in small blocks): a text straddling two blocks; not the images (.resS)
    long_text = "The ancient bridge collapsed behind you, there is no way back now"
    resources = fake.serialized_strings(["Open the treasure chest", long_text, "Rest at the campfire"])
    cut = resources.index(long_text.encode()) + 10
    unity3d = fake.bundle([("resources.assets", resources),
                            ("sharedassets0.assets.resS", fake.serialized_strings(["Texture label here"]))],
                           compression="lz4", block=cut)
    write("data.unity3d", unity3d)
    # StreamingAssets: an Addressables bundle (LZMA) and the text tables (English is read in full, long sentences
    # included; the other languages are not)
    aa = "StreamingAssets/aa/StandaloneWindows64/"
    dialogue = "Long ago, before the kingdom fell, " + "the river carried songs from village to village. " * 10
    write(aa + "items_assets_all.bundle", fake.bundle(
        [("CAB-items", fake.serialized_strings(["Iron Pickaxe", "A sturdy pickaxe for the mines"]))],
        compression="lzma"))
    write(aa + "localization-string-tables-english_assets_all.bundle",
           fake.table_bundles([("Dialogues_en", "en", ["Welcome home, traveler!", dialogue])]))
    write(aa + "localization-string-tables-french_assets_all.bundle",
           fake.table_bundles([("Dialogues_fr", "fr", ["Bienvenue chez toi, voyageur !"])]))
    write(aa + "broken.bundle", b"UnityFS\x00non proprio")
    # a large file read in pieces: a text straddling two pieces
    old_piece = unity_objects._PIECE
    unity_objects._PIECE = 4096
    try:
        big = bytearray(b"\x00" * 4090)
        big += fake.serialized_strings(["Across the chunk boundary we go"], padding=b"")
        write("level0", bytes(big) + b"\x00" * 9000)
        lines = []
        texts = adapter_unity.extract_texts(game, adapter_unity.analyze(game), "en", lines.append)
    finally:
        unity_objects._PIECE = old_piece
    expected_list = ["Harvest the golden wheat before winter", "Talk to the mayor", "Open the treasure chest",
              long_text, "Rest at the campfire", "Iron Pickaxe", "A sturdy pickaxe for the mines",
              "Welcome home, traveler!", "Across the chunk boundary we go"]
    check("pre-translation: game code in a module of its own, compressed data.unity3d (text straddling two "
              "blocks), LZMA bundle, English table (long sentences too), large file read in pieces",
              all(t in texts for t in expected_list) and dialogue in texts)
    check("pre-translation: no third-party libraries, images (.resS) or tables of other languages; damaged bundle "
              "skipped",
              not any(t in texts for t in ("Unexpected end when reading the JSON document", "Texture label here",
                                           "Bienvenue chez toi, voyageur !")))
    check("pre-translation: the text table first, then the game files",
              texts.index("Welcome home, traveler!") < texts.index("Across the chunk boundary we go")
              < texts.index("Open the treasure chest"))
    check("pre-translation: the log says what it read",
              any("Unity Localization text tables" in r for r in lines)
              and any("Game bundles: read" in r for r in lines))
    # time limit used up: the bundles are left to the live translation, the rest is read
    unity_texts.forget()
    old = unity_texts.MAX_BUNDLE_SECONDS
    unity_texts.MAX_BUNDLE_SECONDS = -1
    try:
        lines = []
        texts = adapter_unity.extract_texts(game, adapter_unity.analyze(game), "en", lines.append)
    finally:
        unity_texts.MAX_BUNDLE_SECONDS = old
    check("pre-translation: with the bundle time used up, no bundles (it says so) but the rest is read",
              "Open the treasure chest" not in texts and "Talk to the mayor" in texts
              and any("read 0 of" in r and "live translation" in r for r in lines))


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    # the fake game's translation memory: never among the real data
    project.DATA_ROOT = os.path.join(base, "data_folder")
    adapter_unity.is_running = lambda *_: False
    prepare_components(os.path.join(base, "components"))
    memory = adapter_unity._memory_folder(NAME)
    if os.path.exists(memory):
        shutil.rmtree(memory)

    game = os.path.join(base, "game")
    create_game(game)
    before = sorted(os.listdir(game))
    info = adapter_unity.analyze(game)
    check("analysis: mono x64 Unity 6000.3.12f1", (info["backend"], info["architecture"], info["unity_version"])
              == ("mono", "x64", "6000.3.12f1"))

    # 1) installation with detected language
    lines = []
    adapter_unity.install(game, "auto", "it", NAME, lines.append)
    check("detected language: English", any("English (en)" in r for r in lines))
    check("files installed", all(os.path.exists(os.path.join(game, *p.split("/"))) for p in (
        "winhttp.dll", "doorstop_config.ini", "BepInEx/core/BepInEx.dll",
        "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.BepInEx.dll")))
    c = config(game)
    check("config: Google V2, it, en, 500, no batching", all(x in c for x in (
        "Endpoint=GoogleTranslateV2", "Language=it", "FromLanguage=en", "MaxCharactersPerTranslation=500",
        "EnableBatching=False")))
    with open(os.path.join(game, *adapter_unity.CONFIG_BEPINEX.split("/")), encoding="utf-8") as f:
        check("Unity 6: BepInEx starts at the first MonoBehaviour (no crash at startup)",
                  "Type = MonoBehaviour" in f.read())
    m = adapter_unity.read_manifest(game)
    check("complete manifest (changelog excluded)", m and not m["in_progress"] and len(m["file"]) == 8
              and m["root_before"] == before and not os.path.exists(os.path.join(game, "changelog.txt")))

    # 2) simulate the game's first start
    os.makedirs(os.path.join(game, "BepInEx", "Translation", "it", "Text"))
    open(os.path.join(game, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt"), "w",
         encoding="utf-8").write("Start a new game=Inizia una nuova partita\nSettings and options=Impostazioni e opzioni\n")
    open(os.path.join(game, "BepInEx", "LogOutput.log"), "w", encoding="utf-8").write(
        "[Message:   BepInEx] Chainloader started\n[Info   :   BepInEx] Loading [XUnity Auto Translator 5.6.3.1]\n"
        "[Message:   BepInEx] Chainloader startup complete\n")
    open(os.path.join(game, "preloader_20261013.log"), "w").write("artifact")
    open(os.path.join(game, *adapter_unity.SERVICE_STATE.split("/")), "w", encoding="utf-8").write(
        "# Scritto dal plugin di PatchSmith a ogni avvio del gioco\r\nEsito=python-mancante\r\n"
        "Data=2026-10-18 04:29:33\r\nProcesso=1234\r\nProgramma=C:\\Python311\\pythonw.exe\r\nDettaglio=\r\n")
    # XUnity rewrites the config with all the keys: simulate an extra key and a comment
    open(os.path.join(game, "BepInEx", "config", "AutoTranslatorConfig.ini"), "w", encoding="utf-8").write(
        "[Service]\nEndpoint=GoogleTranslateV2\nFallbackEndpoint=\n\n[General]\nLanguage=it\nFromLanguage=en\n"
        "\n[Behaviour]\nMaxCharactersPerTranslation=500\nEnableBatching=True\nHandleRichText=True\n")
    lines = []
    adapter_unity.state(game, NAME, "it", lines.append)
    check("status: BepInEx and XUnity loaded, 2 phrases", any("OK  BepInEx has been launched" in r for r in lines)
              and any("OK  XUnity loaded" in r for r in lines)
              and any("Translated phrases so far: 2" in r for r in lines))
    check("status: how the start of PatchSmith's translator went (plugin from an earlier version)",
              adapter_unity.read_service_state(game).get("Outcome") == "python-missing"
              and any("last game start: python-missing (2026-10-18 04:29:33)" in r for r in lines))

    # 3) already installed: language change without losing the other keys
    adapter_unity.install(game, "en", "es", NAME, silent)
    c = config(game)
    check("reconfigure: Language=es, our keys enforced, the others kept", "Language=es" in c
              and "HandleRichText=True" in c and "EnableBatching=False" in c and "EnableBatching=True" not in c
              and "FallbackEndpoint=" in c and c.count("[General]") == 1)
    adapter_unity.install(game, "en", "it", NAME, silent)

    # 3b) translation fixed by hand in the game: a new "Reapply" does not overwrite it
    alive = os.path.join(game, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
    open(alive, "w", encoding="utf-8").write("Start a new game=Nuova partita (corretta a mano)\n")
    adapter_unity.install(game, "en", "it", NAME, silent)
    check("reapply: fix made in the game kept", "corretta a mano" in open(alive, encoding="utf-8").read())

    # 3c) file removed by the antivirus: it is put back, the rest is not touched
    os.remove(os.path.join(game, "winhttp.dll"))
    adapter_unity.install(game, "en", "it", NAME, silent)
    check("antivirus: missing file put back, translations intact", os.path.exists(os.path.join(game, "winhttp.dll"))
              and "corretta a mano" in open(alive, encoding="utf-8").read())

    # 3d) mod added by the user inside BepInEx: it must not be deleted
    os.makedirs(os.path.join(game, "BepInEx", "plugins", "UserMod"))
    open(os.path.join(game, "BepInEx", "plugins", "UserMod", "UserMod.dll"), "wb").write(b"mod")
    adapter_unity.uninstall(game, NAME, silent)
    mod = os.path.join(game, "BepInEx", "plugins", "UserMod", "UserMod.dll")
    remaining = [os.path.relpath(os.path.join(r, f), game)
                 for r, _, fs in os.walk(os.path.join(game, "BepInEx")) for f in fs]
    check("user's mod left, everything else removed", os.path.exists(mod) and len(remaining) == 1
              and not os.path.exists(os.path.join(game, "winhttp.dll")))
    shutil.rmtree(os.path.join(game, "BepInEx"))
    adapter_unity.install(game, "en", "it", NAME, silent)

    # 4) uninstall: translations saved, folder as it was
    adapter_unity.uninstall(game, NAME, silent)
    check("uninstall: folder identical to before", sorted(os.listdir(game)) == before)
    saved_count = os.path.join(memory, "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
    check("uninstall: translations saved in the memory", os.path.exists(saved_count))

    # 5) reinstall: the translations come back
    adapter_unity.install(game, "en", "it", NAME, silent)
    returned = os.path.join(game, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
    check("reinstall: translations put back", os.path.exists(returned)
              and "corretta a mano" in open(returned, encoding="utf-8").read())

    # 6) file in the root replaced by someone else: not deleted
    open(os.path.join(game, "doorstop_config.ini"), "w").write("modified by hand")
    adapter_unity.uninstall(game, NAME, silent)
    check("file modified by others: left", os.path.exists(os.path.join(game, "doorstop_config.ini"))
              and not os.path.exists(os.path.join(game, "BepInEx")))
    os.remove(os.path.join(game, "doorstop_config.ini"))

    # 7) another loader already present: no writing
    game2 = os.path.join(base, "game-with-mod")
    create_game(game2, conflict="winhttp.dll")
    before2 = sorted(os.listdir(game2))
    try:
        adapter_unity.install(game2, "en", "it", NAME, silent)
        check("conflict: installation rejected", False)
    except adapter_unity.UnityError:
        check("conflict: installation rejected", sorted(os.listdir(game2)) == before2)

    # 8) package with a malicious path: rejected before writing
    game3 = os.path.join(base, "game-malicious-zip")
    create_game(game3)
    before3 = sorted(os.listdir(game3))
    good = components.CATALOG["xunity_bepinex5"]
    components.CATALOG["xunity_bepinex5"] = create_zip(os.path.join(base, "components", "bad.zip"),
                                                      {"../outside.dll": b"x", "BepInEx/plugins/a.dll": b"y"})
    try:
        adapter_unity.install(game3, "en", "it", NAME, silent)
        check("malicious zip: rejected", False)
    except adapter_unity.UnityError:
        check("malicious zip: rejected without writing", sorted(os.listdir(game3)) == before3
                  and not os.path.exists(os.path.join(base, "outside.dll")))
    components.CATALOG["xunity_bepinex5"] = good

    # 9) interruption halfway: everything undone
    original = adapter_unity.configure

    def faulty(*_, **__):
        raise OSError("disk full (simulated)")

    adapter_unity.configure = faulty
    try:
        adapter_unity.install(game3, "en", "it", NAME, silent)
        check("interruption: error reported", False)
    except OSError:
        check("interruption: everything undone", sorted(os.listdir(game3)) == before3)
    adapter_unity.configure = original

    # 9b) process dead halfway through the installation (no undo): "Restore" cleans everything up
    real_write, real_remove = adapter_unity._write_entry, adapter_unity._remove
    writes = []

    def write_then_die(folder, rel, entry):
        if len(writes) == 3:
            raise KeyboardInterrupt("process closed (simulated)")
        writes.append(rel)
        real_write(folder, rel, entry)

    adapter_unity._write_entry = write_then_die
    adapter_unity._remove = lambda *a, **k: []  # simulates the death: no undo
    try:
        adapter_unity.install(game3, "en", "it", NAME, silent)
    except KeyboardInterrupt:
        pass
    adapter_unity._write_entry, adapter_unity._remove = real_write, real_remove
    m3 = adapter_unity.read_manifest(game3)
    check("hard interruption: manifest with the complete list", m3 and m3["in_progress"] and len(m3["file"]) == 8)
    adapter_unity.uninstall(game3, NAME, silent)
    check("hard interruption: the restore cleans everything up", sorted(os.listdir(game3)) == before3)

    # 9c) tampered manifest: nothing is deleted
    game4 = os.path.join(base, "game-tampered-manifest")
    create_game(game4)
    forged = {"version": 2, "patchsmith": True, "root_before": [], "created_folders": ["Game_Data"],
             "file": {"../outside.txt": "0" * 64}, "in_progress": False}
    open(os.path.join(game4, adapter_unity.MANIFEST), "w").write(json.dumps(forged))
    try:
        adapter_unity.uninstall(game4, NAME, silent)
        check("tampered manifest: rejected", False)
    except adapter_unity.UnityError:
        check("tampered manifest: nothing deleted", os.path.isdir(os.path.join(game4, "Game_Data")))

    # 9d) pre-translation: extraction from the assets (length + UTF-8) with the filters
    game5 = os.path.join(base, "game-pretranslation")
    create_game(game5)

    def serialize(t):
        b = t.encode("utf-8")
        return struct.pack("<i", len(b)) + b + b"\x00" * ((4 - len(b) % 4) % 4)

    content = b"".join(serialize(t) for t in [
        "Start a new game", "Back to Game", "Paper (17)", "EyeTreeLevel_Grass_0", "Base Layer.Run",
        "저택에 오신 것을 환영합니다.", "joystick 4 analog 1",
        "Tudo vai acabar bem, não se preocupe!", "Don't forget, you still have unfinished business.", "English"])
    open(os.path.join(game5, "Game_Data", "resources.assets"), "wb").write(b"\x07\x00" + content)
    texts = adapter_unity.extract_texts(game5, adapter_unity.analyze(game5), "en", silent)
    expected_list = {"Start a new game", "Back to Game", "Don't forget, you still have unfinished business.", "English"}
    check("pre-translation: right texts extracted, junk excluded", expected_list <= set(texts)
              and not any(x in texts for x in ("Paper (17)", "EyeTreeLevel_Grass_0", "Base Layer.Run",
                                               "joystick 4 analog 1")))

    # 9f) pre-translation in today's Unity games: code in other DLLs, compressed data.unity3d, bundles, tables
    test_bundle_extraction(os.path.join(base, "game-bundle"))

    # 9e) XUnity cache: adds only what is missing, keeps the fixes, does not translate the language names
    cache = os.path.join(game5, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
    os.makedirs(os.path.dirname(cache))
    open(cache, "wb").write("﻿Back to Game=Torna al gioco (corretto)\nPortuguês - Brasil=Português - Brasile\n".encode("utf-8"))
    new_lines = adapter_unity.write_xunity_cache(game5, "it", {
        "Back to Game": "Ritorna al gioco", "Start a new game": "Inizia una nuova partita",
        "a=b\nc": "x=y\nz", "English": "Inglese"}, silent)
    loaded = open(cache, "rb").read()
    text = loaded.decode("utf-8-sig")
    check("cache: only new additions, fix kept", new_lines == 3 and "Torna al gioco (corretto)" in text
              and "Ritorna al gioco" not in text and "Start a new game=Inizia una nuova partita" in text)
    check("cache: correct escapes, BOM kept", "a\\=b\\nc=x\\=y\\nz" in text
              and loaded.startswith(b"\xef\xbb\xbf"))
    check("cache: language names unchanged", "English=English" in text
              and "Português - Brasil=Português - Brasil\n" in text)
    soft = {"Dear friend,\x0bthe bridge is closed.": "Caro amico,\x0bil ponte è chiuso.",
            "Night falls\u2028on the valley": "Cala la notte\u2028sulla valle", "Load\x85now": "Carica\x85ora"}
    adapter_unity.write_xunity_cache(game5, "it", soft, silent)
    counts = {}
    adapter_unity.write_xunity_cache(game5, "it", {"Options": "Opzioni"}, silent, counts=counts)
    entries = adapter_unity.xunity_cache_entries(game5, "it")
    lines = open(cache, "rb").read().decode("utf-8-sig").split("\n")
    check("cache: a text with a soft line break stays in one line, also when the file is written again",
          all(entries.get(t) == v for t, v in soft.items()) and len(entries) == 5 + 3 + 1
          and counts == {"additions": 1, "replaced": 0} and len(lines) == 5 + 3 + 1 + 1 and lines[-1] == "")
    open(cache, "wb").write(b"Play=Gioca\r\n\r\nQuit=Esci")  # (by hand, with Windows' line ends)
    adapter_unity.write_xunity_cache(game5, "it", {"Save": "Salva"}, silent)
    check("cache: Windows' line ends, an empty line and no end of line at the end",
          open(cache, "rb").read() == b"Play=Gioca\n\nQuit=Esci\nSave=Salva\n")

    # 10) wrong fingerprint: the component is rejected
    import pathlib
    source = components.path("xunity_bepinex5")
    components.CATALOG["xunity_bepinex5"] = dict(good, sha256="0" * 64, url=pathlib.Path(source).as_uri())
    try:
        components.obtain("xunity_bepinex5", silent)
        check("wrong fingerprint: rejected", False)
    except components.ComponentError:
        check("wrong fingerprint: rejected", True)

    shutil.rmtree(memory, ignore_errors=True)
    test_live(base)
    test_il2cpp(base)
    test_il2cpp_own_tables(base)
    test_font(base)
    test_renew_xunity(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


def test_font(base):
    """The font of Windows that XUnity uses for the letters missing from the game's fonts: only for the languages with
    letters that cannot be replaced; the one chosen by the player stays."""
    real, windows = os.environ.get("SystemRoot"), os.path.join(base, "windows")
    os.makedirs(os.path.join(windows, "Fonts"))
    for name in ("segoeui.ttf", "YuGothR.ttc", "msgothic.ttc", "simsun.ttc", "malgun.ttf"):
        open(os.path.join(windows, "Fonts", name), "wb").close()
    game = os.path.join(base, "font-game")
    os.makedirs(game)
    path = os.path.join(game, *adapter_unity.CONFIG_XUNITY.split("/"))

    def written(a):
        adapter_unity.configure(game, "en", a, imgui=False, textmesh=False)
        return adapter_unity.read_ini(path)["Behaviour"].get(adapter_unity.FONT_KEY)
    os.environ["SystemRoot"] = windows
    try:
        found = [written(a) for a in ("it", "pt-BR", "ru", "ja", "zh-CN", "pl", "it")]
        check("missing letters: a font of Windows for Russian, Japanese, Chinese (the one that is there), Polish; none "
              "for Italian and Portuguese, and it is removed with the language (%s)" % found,
              found == [None, None, "Segoe UI", "Yu Gothic", "SimSun", "Segoe UI", ""])
        check("missing letters: no font of that alphabet in Windows: nothing written",
              written("th") == "" and adapter_unity.fallback_font(os.path.join(base, "no-game"), "th") is None)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(adapter_unity.FONT_KEY + "=", adapter_unity.FONT_KEY + "=my_font_bundle"))
        check("missing letters: the font chosen by the player stays", written("ru") == written("it") == "my_font_bundle")
    finally:
        os.environ["SystemRoot"] = real


def test_renew_xunity(base):
    """XUnity installed by an earlier PatchSmith: today's takes its place, without touching BepInEx, the configuration
    and the translations; not if somebody changed its files, or without internet; an error halfway undoes everything."""
    today = components.CATALOG["xunity_bepinex5"]
    plugins = "BepInEx/plugins/XUnity.AutoTranslator/"
    newer = create_zip(os.path.join(components.FOLDER, "xu-new.zip"), {
        "BepInEx/core/XUnity.Common.dll": b"common 2",
        plugins + "XUnity.AutoTranslator.Plugin.BepInEx.dll": b"plugin 2", plugins + "New.dll": b"new"})
    newer["version"] = "test 2"
    results, real_write = {}, adapter_unity._write_entry

    def path(folder, rel):
        return os.path.join(folder, *rel.split("/"))
    for name in ("replaced", "file-missing", "changed", "offline", "error"):
        folder = os.path.join(base, "renew-" + name)
        create_game(folder)
        clean = fingerprints(folder)
        adapter_unity.install(folder, "en", "it", NAME + "-" + name, silent)
        translations = path(folder, "BepInEx/Translation/it/Text/_AutoGeneratedTranslations.txt")
        os.makedirs(os.path.dirname(translations), exist_ok=True)
        open(translations, "wb").write(b"Play=Gioca\n")
        if name == "changed":
            open(path(folder, plugins + "Translators/GoogleTranslate.dll"), "wb").write(b"by hand")
        if name == "file-missing":
            os.remove(path(folder, "BepInEx/core/XUnity.Common.dll"))
        before, written = fingerprints(folder), []

        def write(where, rel, entry):
            if rel.endswith("New.dll"):
                raise OSError("disk full")
            real_write(where, rel, entry)
            written.append(rel)
        components.CATALOG["xunity_bepinex5"] = dict(newer, **({
            "sha256": "0" * 64, "url": "file:///missing/x", "file": "gone.zip"} if name == "offline" else {}))
        lines = []
        try:
            if name == "error":
                adapter_unity._write_entry = write
            try:
                adapter_unity.install(folder, "en", "it", NAME + "-" + name, lines.append)
            except OSError as e:
                lines.append(str(e))
        finally:
            adapter_unity._write_entry = real_write
            components.CATALOG["xunity_bepinex5"] = today
        now, m = fingerprints(folder), adapter_unity.read_manifest(folder)
        changed = {k.replace(os.sep, "/") for k in set(before) | set(now) if before.get(k) != now.get(k)}
        intact = open(translations, "rb").read() == b"Play=Gioca\n" and all(
            now.get(k.replace("/", os.sep)) == h for k, h in m["file"].items() if name != "changed")
        adapter_unity.uninstall(folder, NAME + "-" + name, silent)
        results[name] = (m["components"]["xunity_bepinex5"], intact, changed - {adapter_unity.MANIFEST},
                         fingerprints(folder) == clean, any("can't be downloaded" in r for r in lines))
    files = {"BepInEx/core/XUnity.Common.dll", plugins + "XUnity.AutoTranslator.Plugin.BepInEx.dll",
             plugins + "New.dll", plugins + "Translators/GoogleTranslate.dll"}
    check("older XUnity: replaced by today's (also with a file missing), the rest untouched, restore identical (%s)"
          % (results["replaced"][:2],), results["replaced"] == ("test 2", True, files, True, False)
          and results["file-missing"] == ("test 2", True, files, True, False))
    check("older XUnity: files changed by somebody, or no internet: the one in the game stays",
          results["changed"][0] == results["offline"][0] == "test" and not results["changed"][2]
          and results["offline"][1:] == (True, set(), True, True))
    check("older XUnity: an error halfway puts the old one back, whole",
          results["error"] == ("test", True, set(), True, False))


def test_il2cpp_own_tables(base):
    """64-bit IL2CPP game with a few texts in tables of its own (adapter_unity_assets): they could be only a part of
    the game, so they are translated in its files and XUnity is installed too; with many, only the tables."""
    from patchsmith import auto as automatic, backend
    prepare_components(os.path.join(base, "own-components"))
    automatic.PROFILES_FOLDER = os.path.join(base, "own-profiles")
    os.makedirs(automatic.PROFILES_FOLDER)
    # (with the "fake" translator nothing is written for XUnity: here it takes the place of a real one, no network)
    real_create, real_compile = automatic.create_backend, adapter_unity._compile_plugin
    automatic.create_backend = lambda name, log=print: backend.Fake()
    adapter_unity._compile_plugin = _fake_plugin
    try:
        _own_tables(base, automatic)
    finally:
        automatic.create_backend, adapter_unity._compile_plugin = real_create, real_compile


def _own_tables(base, automatic):

    def table(n, *codes):
        return json.dumps([dict({c: "The %s guards %d gates (%s)" % (("wolf", "raven", "badger")[k % 3], k, c)
                                 for c in codes}, key="k%d" % k) for k in range(n)])

    def translate(name, text, folder=None):
        game = folder or os.path.join(base, name)
        path = os.path.join(game, "Game_Data", "resources.assets")
        if not folder:
            create_il2cpp_game(game)
            with open(path, "wb") as f:
                f.write(fake.serialized_file([fake.text_asset("Texts", text)], trees=False))
        before = open(path, "rb").read()
        lines = []
        profile, _full, d = automatic.analyze_and_translate(game, "en", "it", backend="mymemory", log=lines.append)
        r = d.get("outcome")
        return game, path, before, profile, (r.code, r.engine), adapter_unity.manifest_present(game), lines

    def english(path):
        return {t for _, t in adapter_unity.adapter_unity_assets.AssetsFile(path, "en").texts() if "(en)" in t
                and t.startswith("The ")}

    game, path, before, profile, outcome, mod, _ = translate("own-few", table(60, "en", "de"))
    with open(path, "rb") as f:
        first = f.read()
    check("IL2CPP, a few texts in the game's tables: XUnity installed and the tables translated too",
          outcome == ("OK", "unity") and mod and first != before and not english(path))
    _, _, _, _, outcome, mod, lines = translate("own-few", None, game)
    check("IL2CPP, a few texts in the game's tables: translated again, the original texts are read from the backup",
          outcome == ("OK", "unity") and mod and open(path, "rb").read() == first
          and any("60 texts" in r for r in lines))
    automatic.restore(game, silent)
    check("IL2CPP, a few texts in the game's tables: restored, mod removed and file identical",
          open(path, "rb").read() == before and not adapter_unity.manifest_present(game)
          and not any("patchsmith" in n for n in os.listdir(os.path.dirname(path))))
    game, path, before, _, outcome, mod, _ = translate("own-official", table(60, "en", "it"))
    check("IL2CPP, a few texts already in Italian: not taken for an official translation, XUnity installed",
          outcome == ("OK", "unity") and mod and open(path, "rb").read() == before)
    game, path, before, _, outcome, mod, _ = translate("own-many", table(320, "en", "de"))
    check("IL2CPP, the game's texts all in its tables: translated there, without mods",
          outcome == ("OK", "unity-localization") and not mod and not english(path))
    # translated before with BepInEx (by an earlier version): the mod goes away, the translation stays in the tables
    old = os.path.join(base, "own-old")
    create_il2cpp_game(old)
    path = os.path.join(old, "Game_Data", "resources.assets")
    with open(path, "wb") as f:
        f.write(before)
    adapter_unity.install(old, "en", "it", "own-old", silent)
    _, _, _, _, outcome, mod, _ = translate("own-old", None, old)
    check("IL2CPP, translated before with BepInEx: replaced by the tables, the mod is removed",
          outcome == ("OK", "unity-localization") and not mod and not english(path)
          and not os.path.exists(os.path.join(old, "BepInEx")))
    # the game's update brings new texts: they are the new original
    with open(path, "wb") as f:
        f.write(fake.serialized_file([fake.text_asset("Texts", table(330, "en", "de"))], trees=False))
    _, _, updated, _, outcome, _, _ = translate("own-old", None, old)
    same = not english(path)
    automatic.restore(old, silent)
    check("the game's own tables: after an update of the game the new texts are translated, and restored",
          outcome == ("OK", "unity-localization") and same and open(path, "rb").read() == updated)


def _fake_plugin(folder, info):
    """Instead of compiling with csc (the fake game's libraries are not real): a fake plugin."""
    dest = os.path.join(folder, *adapter_unity.SERVICE_PLUGIN.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    open(dest, "wb").write(b"MZ fake plugin")


def test_live(base):
    """Who translates the new sentences while playing, with Analyze and translate and with Reapply (automatic):
    always PatchSmith's translator if the plugin can be prepared; otherwise XUnity with Google, but never with Google
    paused."""
    from patchsmith import (auto as automatic, backend, outcome, limiter, ollama,
                            scan)
    prepare_components(os.path.join(base, "live-components"))  # the earlier ones were rejected by test 10
    automatic.PROFILES_FOLDER = os.path.join(base, "profiles")
    real_state, real_compile, real_csc, real_create = (ollama.state, adapter_unity._compile_plugin, adapter_unity._csc,
                                                     automatic.create_backend)
    automatic.create_backend = lambda name, log=print: backend.Fake()  # no network: fake translations
    state = limiter.state_path()

    def unity(name, profile=None):
        game = os.path.join(base, "live", name)
        create_game(game)
        path = os.path.join(automatic.PROFILES_FOLDER, name + ".json")
        scan.save_json(path, dict({"name": name, "game_folder": game.replace(os.sep, "/"),
                                             "engine": "unity", "source_language": "en", "target_language": "it",
                                             "backend": "google", "file": []}, **(profile or {})))
        return game, path

    def full(path, **arguments):
        d = {}
        automatic.unity_full(path, silent, outcome=d, **arguments)
        return d.get("outcome")

    try:
        ollama.state = lambda: "ready"
        adapter_unity._compile_plugin = _fake_plugin
        game, path = unity("with-service", {"backend": "xunity-google"})  # game profile from an earlier version
        e = full(path, backend="google")
        c = config(game)
        check("Google chosen, local translator installed: new phrases to PatchSmith's translator "
                  "(CustomTranslate, no anti-spam, long texts), outcome 'local'",
                  "Endpoint=CustomTranslate" in c and "DisableSpamChecks=True" in c
                  and "MaxCharactersPerTranslation=2500" in c and e.live == "local"
                  and adapter_unity.service_installed(game))
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        check("profile: the chosen translator instead of 'xunity-google'", stored.get("backend") == "google")
        check("window: 'New phrases while playing: PatchSmith, with the local translator'",
                  "New phrases while playing: PatchSmith, with the local translator" in outcome.window(e)["text"])
        automatic.restore(game, silent)
        check("restore: no more XUnity or plugin", not adapter_unity.manifest_present(game))
        d = {}
        automatic.reapply(game, silent, outcome=d)
        check("reapply after restore: PatchSmith's translator again, not Google (U6)",
                  "Endpoint=CustomTranslate" in config(game) and adapter_unity.service_installed(game)
                  and d["outcome"].live == "local")

        ollama.state = lambda: "not installed"
        game, path = unity("no-local")
        e = full(path, backend="google")
        check("without the local translator: PatchSmith's translator anyway (with Google and its pauses), "
                  "outcome 'online'", "Endpoint=CustomTranslate" in config(game) and e.live == "online")
        limiter.Limiter("google", log=None).blocked(429, "test")
        e = full(path, network=False)
        check("... with Google paused and nothing else: outcome 'none' with 'Install the local translator'",
                  "Endpoint=CustomTranslate" in config(game) and e.live == "none"
                  and "install_local" in e.actions and e.extra.get("live_note") == "no_translator")

        adapter_unity._compile_plugin = real_compile
        adapter_unity._csc = lambda: None  # the C# compiler is missing: the plugin cannot be prepared
        game, path = unity("no-csc-paused")
        e = full(path, backend="google")
        c = config(game)
        check("without compiler and with Google paused: no GoogleTranslateV2 (empty Endpoint), outcome "
                  "'none' with 'Create report'", "GoogleTranslateV2" not in c and "\nEndpoint=\n" in c
                  and e.live == "none" and "create_report" in e.actions
                  and not adapter_unity.service_installed(game))
        game, path = unity("install-paused")
        adapter_unity.install(game, "en", "it", "install-paused", silent, local=path)
        check("installation without plugin with Google paused: XUnity without translator, never GoogleTranslateV2",
                  "GoogleTranslateV2" not in config(game) and "\nEndpoint=\n" in config(game))
        os.remove(state)
        game, path = unity("no-csc")
        e = full(path, backend="google")
        check("without compiler, Google free: XUnity with Google alone, outcome 'google' with the explanation",
                  "Endpoint=GoogleTranslateV2" in config(game) and e.live == "google"
                  and e.extra.get("live_note") == "plugin_google")

        class BlockGoogle(backend.Fake):
            """Translates, but meanwhile Google blocks the requests (like a 429 during the pre-translation)."""

            def translate_lines(self, lines, origin, dest_lang):
                limiter.Limiter("google", log=None).blocked(429, "test")
                return super().translate_lines(lines, origin, dest_lang)

        automatic.create_backend = lambda name, log=print: BlockGoogle()
        game, path = unity("blocked-during")
        open(os.path.join(game, "Game_Data", "resources.assets"), "wb").write(b"\x07\x00" + b"".join(
            struct.pack("<i", len(t)) + t.encode("utf-8") for t in ("Start a new game", "Back to the main menu")))
        e = full(path, backend="google")
        check("Google blocked during the pre-translation: XUnity does not use it for new phrases (empty Endpoint)",
                  "GoogleTranslateV2" not in config(game) and "\nEndpoint=\n" in config(game)
                  and e.live == "none" and e.translated_items == 2)
        if os.path.exists(state):
            os.remove(state)

        # the game's names in the game profile, from app.info (prepare)
        game = os.path.join(base, "live", "with-names")
        create_game(game)
        with open(os.path.join(game, "Game_Data", "app.info"), "w", encoding="utf-8") as f:
            f.write("Cup Dog Games LLC\nRubinite")
        path, _ = automatic.prepare(game, "auto", "it", "google", silent)
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        check("prepare: the game's names (company, also without 'LLC', and title from app.info) in the profile, "
                  "not to be translated",
                  stored.get("do_not_translate", [])[:3] == ["Cup Dog Games LLC", "Cup Dog Games", "Rubinite"])
        # a name removed by hand (a title one wants translated) does not come back; one added by hand stays
        stored["do_not_translate"] = [n for n in stored["do_not_translate"] if n != "Rubinite"] + ["Lantern"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(stored, f)
        automatic.prepare(game, "auto", "it", "google", silent)
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        check("prepare: a name removed by hand from 'do_not_translate' does not come back, one added by hand stays",
                  "Rubinite" not in stored["do_not_translate"] and "Lantern" in stored["do_not_translate"]
                  and "Cup Dog Games" in stored["do_not_translate"] and "Rubinite" in stored.get("found_names", []))

        test_live_cache(base, unity, full)
    finally:
        ollama.state, adapter_unity._compile_plugin, adapter_unity._csc = real_state, real_compile, real_csc
        automatic.create_backend = real_create
        if os.path.exists(state):
            os.remove(state)


def test_live_cache(base, unity, full):
    """The XUnity cache: wrong lines written by PatchSmith (translation memory or the live translator's journal) redone
    and replaced with "Analyze and translate"; those changed by hand never."""
    from patchsmith import auto as automatic, backend, xunity_service

    class DictTranslator(backend.Backend):
        name = "test"

        def translate_lines(self, lines, origin, dest_lang):
            return [{"Open the door to the castle": "Apri la porta del castello",
                     "Collect [[0]] coins": "Raccogli [[0]] monete",
                     "Hold [[0]] to leap": "Tieni premuto [[0]] per saltare",
                     # if the line changed by hand were redone, it would get a good translation: this must not
                     # happen
                     "Talk to the guard and the king": "Parla con la guardia e il re"}.get(r, "IT " + r)
                    for r in lines]

    automatic.create_backend = lambda name, log=print: DictTranslator()
    game, path = unity("cache-to-fix")
    full(path, backend="google")  # installation and pre-translation
    name = "cache-to-fix"
    memory = project.memory_path({"name": name, "target_language": "it"})
    saved_count = {"Collect {{A}} coins": "Raccogli monete"}  # machine-written, but it lost the {{A}}
    os.makedirs(os.path.dirname(memory), exist_ok=True)
    for p in (memory, memory[:-5] + ".automatiche.json"):
        with open(p, "w", encoding="utf-8") as f:
            json.dump(saved_count, f)
    with open(xunity_service.journal_path(name), "w", encoding="utf-8") as f:
        for text, journal_outcome in (("Open the door to the castle", "rejected"),
                                      ("Hold {{A}}s to leap", "deferred")):
            f.write(json.dumps({"text": text, "outcome": journal_outcome, "response": text}) + "\n")
    cache = os.path.join(game, "BepInEx", "Translation", "it", "Text", "_AutoGeneratedTranslations.txt")
    with open(cache, "a", encoding="utf-8") as f:
        f.write("Open the door to the castle=Open the door to the castle\nCollect {{A}} coins=Raccogli monete\n"
                "Hold {{A}}s to leap=Hold {{A}}s to leap\nTalk to the guard and the king=Parla con the guard and "
                "the king\nXbox Series=Xbox Series\n")
    flagged = adapter_unity.check_xunity_cache(adapter_unity.xunity_cache_entries(game, "it"), "en", "it")
    check("cache: flags the lines equal to the original with several words, in another language, missing a "
              "{{A}}; not 'Xbox Series' (a name)",
              set(flagged) == {"Open the door to the castle", "Collect {{A}} coins",
                                 "Talk to the guard and the king"}
              and "different placeholders" in flagged["Collect {{A}} coins"][1])
    e = full(path, backend="google")
    entries = adapter_unity.xunity_cache_entries(game, "it")
    check("cache: wrong lines written by PatchSmith or by the live translator (journal: rejected, deferred) "
              "redone and replaced",
              entries["Open the door to the castle"] == "Apri la porta del castello"
              and entries["Collect {{A}} coins"] == "Raccogli {{A}} monete"
              and entries["Hold {{A}}s to leap"] == "Tieni premuto {{A}}s per saltare"
              and e.extra.get("cache_fixed") == 3)
    check("cache: the line changed by hand (even if it looks wrong) and the name stay as they are",
              entries["Talk to the guard and the king"] == "Parla con the guard and the king"
              and entries["Xbox Series"] == "Xbox Series")
    # writing: a line is replaced only if it still has the expected translation
    with open(cache, "a", encoding="utf-8") as f:
        f.write("Quit=Esci (a mano)\n")
    counts = {}
    adapter_unity.write_xunity_cache(game, "it", {"Quit": "Esci", "Talk to the guard and the king": "Parla con la "
                                                    "guardia e il re"}, silent,
                                      substitute={"Quit": "Quit", "Talk to the guard and the king": "Parla con the "
                                                   "guard and the king"}, counts=counts)
    entries = adapter_unity.xunity_cache_entries(game, "it")
    check("cache: a line changed after the check is not replaced; the expected one is",
              entries["Quit"] == "Esci (a mano)"
              and entries["Talk to the guard and the king"] == "Parla con la guardia e il re"
              and counts == {"additions": 0, "replaced": 1})

    # the user's glossary: also the sentences met while playing (translation memory and cache, not the game's files)
    from patchsmith import glossary

    class Obedient(DictTranslator):
        uses_context = True

        def translate_lines(self, lines, origin, dest_lang, contexts=None):
            return ["La melma dorme" if r == "The slime is asleep" else x
                    for r, x in zip(lines, super().translate_lines(lines, origin, dest_lang))]
    automatic.create_backend = lambda name, log=print: Obedient()
    met = {"The slime is asleep": "Il blob dorme", "A slime blocks the road": "Un blob blocca la strada"}
    for p in (memory, memory[:-5] + ".automatiche.json"):
        with open(p, encoding="utf-8") as f:
            saved = json.load(f)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(saved, **met), f)
    with open(cache, "a", encoding="utf-8") as f:
        f.write("The slime is asleep=Il blob dorme\nA slime blocks the road=Un blobbone blocca la strada\n")
    glossary.save(glossary.path({"name": name, "target_language": "it"}), {"slime": "melma"}, {})
    full(path, backend="google")
    entries = adapter_unity.xunity_cache_entries(game, "it")
    check("cache: with the user's glossary the line that had the previous translation is redone, the one changed by "
              "hand stays (%r)" % entries.get("The slime is asleep"),
              entries["The slime is asleep"] == "La melma dorme"
              and entries["A slime blocks the road"] == "Un blobbone blocca la strada")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
