"""Safety net against problems already solved on real games coming back, without games and without network.

Usage: python -I test/test_regressions.py <empty_temp_folder>
Covers:
- Unity 6 (One Million Coins): BepInEx starts at the first MonoBehaviour (bepinex_entrypoint), the other versions are
  not touched, an existing configuration is kept;
- Unity games with the interface in IMGUI (uses_imgui) or with TextMesh (uses_textmesh) and keys written in XUnity's
  configuration (_config_values);
- Unity Localization: catalog that checks the hash (CRC) of the bundles (checked_crc);
- the local translator's number check: '2.5' does not make the check crash (numbers in words only for integers);
- web games: key names (<kbd>, class="key") are left untranslated, words like Delete are translated elsewhere
  (with node.js, if present, also the real injector; without it, only the check of the code);
- the real logs in test/data/signals: present, with their signal, anonymous;
- HTTPS with an older Python (OpenSSL 1.1.1): the context of the downloads and of the online translators accepts the
  chain at a certificate of Windows, as Python 3.13+ (github.com was refused with a cross-signed root).
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import adapter_unity, adapter_unity_loc, adapter_webui, backend, dotnet, project  # noqa: E402

OUTCOMES = []
SIGNALS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "signals")


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def read_file(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# --- Unity 6: BepInEx entry point -------------------------------------------------------------------

# as BepInEx 5 writes it at first start (reduced): the entry point section is in the middle of the others
CFG_BEPINEX = """[Caching]

## Enable/disable assembly metadata cache
# Setting type: Boolean
# Default value: true
EnableAssemblyCache = true

[Preloader.Entrypoint]

## The local filename of the assembly to target.
# Setting type: String
# Default value: UnityEngine.dll
Assembly = UnityEngine.CoreModule.dll

## The name of the type in the entrypoint assembly to search for the entrypoint method.
# Setting type: String
# Default value: Application
Type = Application

## The name of the method in the specified entrypoint assembly and type to hook and load Chainloader from.
# Setting type: String
# Default value: .cctor
Method = .cctor

[Logging.Disk]

# Setting type: Boolean
# Default value: true
Enabled = true

[Other]
Type = DoNotTouch
"""


def _section(text, name):
    lines, inside = [], False
    for line in text.splitlines():
        m = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if m:
            inside = m.group(1).strip() == name
        elif inside:
            lines.append(line.strip())
    return lines


def test_entrypoint(base):
    cfg = lambda g: os.path.join(g, *adapter_unity.CONFIG_BEPINEX.split("/"))  # noqa: E731

    new = os.path.join(base, "unity6-new")
    os.makedirs(new)
    check("Unity 6 without configuration: set", adapter_unity.bepinex_entrypoint(new, "6000.6.0f1"))
    entries = _section(read_file(cfg(new)), "Preloader.Entrypoint")
    check("Unity 6 without configuration: Type = MonoBehaviour with Assembly and Method",
              "Type = MonoBehaviour" in entries and "Assembly = UnityEngine.CoreModule.dll" in entries
              and "Method = .cctor" in entries)

    existing = os.path.join(base, "unity6-existing")
    write(cfg(existing), CFG_BEPINEX)
    check("Unity 6 with BepInEx configuration: set",
              adapter_unity.bepinex_entrypoint(existing, "6000.3.12f1"))
    text = read_file(cfg(existing))
    entries = _section(text, "Preloader.Entrypoint")
    check("existing configuration: a single Type, = MonoBehaviour",
              [v for v in entries if v.startswith("Type")] == ["Type = MonoBehaviour"])
    check("existing configuration: the other lines stay (comments, Assembly, Method, other sections)",
              "# Default value: Application" in entries and "Assembly = UnityEngine.CoreModule.dll" in entries
              and "Method = .cctor" in entries and "EnableAssemblyCache = true" in _section(text, "Caching")
              and "Enabled = true" in _section(text, "Logging.Disk")
              and _section(text, "Other") == ["Type = DoNotTouch"])
    adapter_unity.bepinex_entrypoint(existing, "6000.3.12f1")
    check("existing configuration: repeating changes nothing", read_file(cfg(existing)) == text)

    without_section = os.path.join(base, "unity6-without-section")
    write(cfg(without_section), "[Caching]\nEnableAssemblyCache = true\n")
    adapter_unity.bepinex_entrypoint(without_section, "6000.0.23f1")
    text = read_file(cfg(without_section))
    check("configuration without the section: added at the end, the rest stays",
              "Type = MonoBehaviour" in _section(text, "Preloader.Entrypoint")
              and _section(text, "Caching") == ["EnableAssemblyCache = true", ""])

    old = os.path.join(base, "unity2022")
    write(cfg(old), CFG_BEPINEX)
    check("Unity 2022: not touched", not adapter_unity.bepinex_entrypoint(old, "2022.3.10f1")
              and read_file(cfg(old)) == CFG_BEPINEX)
    empty_game = os.path.join(base, "unity2022-empty")
    os.makedirs(empty_game)
    check("Unity 2022 without configuration: no file created",
              not adapter_unity.bepinex_entrypoint(empty_game, "2022.3.10f1") and not os.path.exists(cfg(empty_game)))
    check("unknown version: not touched", not adapter_unity.bepinex_entrypoint(empty_game, None)
              and not adapter_unity.bepinex_entrypoint(empty_game, "x.y") and not os.path.exists(cfg(empty_game)))


# --- Unity: IMGUI and XUnity configuration ---------------------------------------------------------

def unity_game(folder, code):
    """Fake Unity Mono game: Game.exe, Game_Data/Managed/Assembly-CSharp.dll with these bytes (None = without)."""
    managed = os.path.join(folder, "Game_Data", "Managed")
    os.makedirs(managed)
    with open(os.path.join(folder, "Game.exe"), "wb") as f:
        f.write(b"MZ")
    if code is not None:
        with open(os.path.join(managed, "Assembly-CSharp.dll"), "wb") as f:
            f.write(b"MZ\x00" + code + b"\x00end")
    return folder


def test_imgui(base):
    imgui = unity_game(os.path.join(base, "imgui"), b"OnGUI\x00GUIStyle\x00GUILayout")
    check("IMGUI: OnGUI + GUIStyle -> yes", adapter_unity.uses_imgui(imgui))
    check("IMGUI: OnGUI + GUIContent -> yes",
              adapter_unity.uses_imgui(unity_game(os.path.join(base, "imgui-content"), b"OnGUI\x00GUIContent")))
    check("IMGUI: OnGUI alone (just a method with that name) -> no",
              not adapter_unity.uses_imgui(unity_game(os.path.join(base, "ongui-only"), b"OnGUI\x00Update")))
    check("IMGUI: UGUI/TextMeshPro interface -> no",
              not adapter_unity.uses_imgui(unity_game(os.path.join(base, "ugui"), b"TextMeshProUGUI\x00GUIStyle")))
    check("IMGUI: without Assembly-CSharp.dll -> no",
              not adapter_unity.uses_imgui(unity_game(os.path.join(base, "without-code"), None)))
    check("IMGUI: folder that is not a Unity game -> no", not adapter_unity.uses_imgui(base))
    # the interface in a module of the game (asmdef, like SunHaven.Core.dll or Mouse.dll), not in Assembly-CSharp
    module = unity_game(os.path.join(base, "imgui-module"), b"Update\x00TextMeshProUGUI")
    with open(os.path.join(module, "Game_Data", "Managed", "Game.Interface.dll"), "wb") as f:
        f.write(b"MZ\x00OnGUI\x00GUILayout\x00end")
    check("IMGUI: OnGUI + GUILayout in a module of the game (not Assembly-CSharp) -> yes",
              adapter_unity.uses_imgui(module))
    third_party = unity_game(os.path.join(base, "imgui-third-party"), b"Update\x00TextMeshProUGUI")
    for name in ("Sirenix.Utilities.dll", "UnityEngine.IMGUIModule.dll", "QFSW.QC.dll", "UnityGLTFScripts.dll"):
        with open(os.path.join(third_party, "Game_Data", "Managed", name), "wb") as f:
            f.write(b"MZ\x00OnGUI\x00GUIStyle\x00end")
    check("IMGUI: OnGUI only in the engine or in third-party libraries (Sirenix, console, GLTF) -> no",
              not adapter_unity.uses_imgui(third_party))
    managed_folder = os.path.join(third_party, "Game_Data", "Managed")
    for name in ("Assembly-CSharp-firstpass.dll", "SunHaven.Core.dll", "Mouse.dll", "Newtonsoft.Json.dll",
                 "System.Core.dll", "mscorlib.dll", "I2Localization.dll", "Rewired_Core.dll", "Game.Editor.dll"):
        with open(os.path.join(managed_folder, name), "wb") as f:
            f.write(b"MZ")
    check("game DLLs: Assembly-CSharp first, then the game's modules; engine, .NET, third-party and editor ones: no",
              [os.path.basename(p) for p in adapter_unity.game_assembly(os.path.join(third_party, "Game_Data"))]
              == ["Assembly-CSharp.dll", "Assembly-CSharp-firstpass.dll", "Mouse.dll", "SunHaven.Core.dll"])
    # old Unity games written in UnityScript: their code is Assembly-UnityScript (almost always with OnGUI);
    # UnityScript.Lang.dll and Boo.Lang.dll are the language's libraries
    old = unity_game(os.path.join(base, "imgui-unityscript"), None)
    managed_folder = os.path.join(old, "Game_Data", "Managed")
    for name, byte in (("Assembly-UnityScript.dll", b"MZ\x00OnGUI\x00GUIStyle\x00end"),
                       ("Assembly-UnityScript-firstpass.dll", b"MZ"), ("UnityScript.Lang.dll", b"MZ"),
                       ("Boo.Lang.dll", b"MZ\x00OnGUI\x00GUIStyle\x00end")):
        with open(os.path.join(managed_folder, name), "wb") as f:
            f.write(byte)
    check("game DLLs: Assembly-UnityScript (old games) yes, the UnityScript and Boo libraries no; IMGUI "
              "in Assembly-UnityScript -> yes",
              [os.path.basename(p) for p in adapter_unity.game_assembly(os.path.join(old, "Game_Data"))]
              == ["Assembly-UnityScript.dll", "Assembly-UnityScript-firstpass.dll"]
              and adapter_unity.uses_imgui(old))
    text = read_file(adapter_unity.configure(imgui, "en", "it"))
    check("configure: IMGUI turned on automatically for an IMGUI game",
              "[TextFrameworks]" in text and "EnableIMGUI=True" in text)
    ugui = os.path.join(base, "ugui")
    check("configure: no IMGUI key for the other games",
              "EnableIMGUI" not in read_file(adapter_unity.configure(ugui, "en", "it")))


# the part of Unity that the fake games below are compiled against (with the real compiler: real .NET metadata)
ENGINE_CODE = """
namespace UnityEngine {
    public class Component { public T GetComponent<T>() { return default(T); } public bool enabled; }
    public class MonoBehaviour : Component { }
    public class TextMesh : Component { public string text { get; set; } }
}
namespace UnityEngine.UI { public class Text : Component { public string text { get; set; } } }
"""
SIGN_CODE = """
public class Sign : UnityEngine.MonoBehaviour {
    public UnityEngine.TextMesh myTextMesh;
    void Start() { myTextMesh.text = "Welcome to the village"; }
}
"""
# the demonstration classes that TextMeshPro puts into the game's code (here also with a coroutine: a nested class)
EXAMPLES_CODE = """
namespace TMPro.Examples {
    public class Benchmark01 : UnityEngine.MonoBehaviour {
        private UnityEngine.TextMesh m_textMesh;
        System.Collections.IEnumerator Start() {
            m_textMesh = GetComponent<UnityEngine.TextMesh>();
            m_textMesh.text = "The count is: ";
            yield return null;
            m_textMesh.text = "0";
        }
    }
}
"""
MENU_CODE = """
public class Menu : UnityEngine.MonoBehaviour {
    public UnityEngine.UI.Text title;
    void Start() { title.text = "Start a new game"; }
}
"""


def compiled_unity_game(folder, **assemblies):
    """Fake Unity Mono game whose DLLs are really compiled: {name of the DLL (_ for . and -): C# code}."""
    unity_game(folder, None)
    managed = os.path.join(folder, "Game_Data", "Managed")
    for name, code in [("UnityEngine", ENGINE_CODE)] + list(assemblies.items()):
        source = os.path.join(folder, name + ".cs")
        write(source, code)
        dll = os.path.join(managed, name.replace("__", "-").replace("_", ".") + ".dll")
        r = subprocess.run([adapter_unity._csc(), "-nologo", "-target:library", "-nowarn:169,649,414", "-out:" + dll]
                           + ([] if name == "UnityEngine" else ["-r:" + os.path.join(managed, "UnityEngine.dll")])
                           + [source], capture_output=True, timeout=180)
        if r.returncode:
            raise SystemExit("csc: " + r.stdout.decode("utf-8", "replace"))
        os.remove(source)
    return folder


def test_textmesh(base):
    def uses(name, **assemblies):
        return adapter_unity.uses_textmesh(compiled_unity_game(os.path.join(base, "textmesh-" + name), **assemblies))

    check("TextMesh: the game's code writes a text in it -> yes", uses("sign", Assembly__CSharp=SIGN_CODE))
    check("TextMesh: only looked up with GetComponent<TextMesh>() -> yes", uses("lookup", Assembly__CSharp="""
        public class Door : UnityEngine.MonoBehaviour {
            void Open() { GetComponent<UnityEngine.TextMesh>().enabled = true; } }"""))
    check("TextMesh: in a module of the game, not in Assembly-CSharp -> yes",
          uses("module", Assembly__CSharp=MENU_CODE, SunHaven_Core=SIGN_CODE))
    check("TextMesh: UGUI interface -> no", not uses("ugui", Assembly__CSharp=MENU_CODE))
    check("TextMesh: a class of the game with the same name -> no", not uses("homonym", Assembly__CSharp="""
        namespace Game { public class TextMesh { public string text; }
        public class Label { TextMesh t = new TextMesh(); void Show() { t.text = "Hello"; } } }"""))
    check("TextMesh: only in TextMeshPro's demonstration classes (TMPro.Examples) -> no",
          not uses("examples", Assembly__CSharp=MENU_CODE + EXAMPLES_CODE))
    both = os.path.join(base, "textmesh-both")
    check("TextMesh: in the demonstration classes and in the game's own -> yes",
          uses("both", Assembly__CSharp=SIGN_CODE + EXAMPLES_CODE))
    check("TextMesh: only in a third-party library -> no",
          not uses("third-party", Assembly__CSharp=MENU_CODE, Febucci_TextAnimator=SIGN_CODE))
    assembly = dotnet.Assembly(os.path.join(both, "Game_Data", "Managed", "Assembly-CSharp.dll"))
    check(".NET metadata: the classes that use a type of another assembly, a coroutine as its outer class; None if "
          "the type is never named", assembly.classes_using("UnityEngine", "TextMesh")
          == {"Sign", "TMPro.Examples.Benchmark01"} and assembly.classes_using("UnityEngine", "Rigidbody") is None)
    check("TextMesh: unreadable DLL, folder that is not a Unity game -> no", not adapter_unity.uses_textmesh(
        unity_game(os.path.join(base, "textmesh-broken"), b"TextMesh\x00")) and not adapter_unity.uses_textmesh(base))
    # truncated (interrupted download) and with impossible table sizes (obfuscated): refused at once, not read forever
    path = os.path.join(both, "Game_Data", "Managed", "Assembly-CSharp.dll")
    with open(path, "rb") as f:
        whole = f.read()
    tables = whole.index(b"#~\x00\x00")  # the stream's position and size are just before its name
    rows = whole.index(b"BSJB") + int.from_bytes(whole[tables - 8:tables - 4], "little") + 24 + 4  # of TypeRef
    damaged = []
    for name, data in (("truncated", whole[:len(whole) // 2] + b"TextMesh\x00"),
                       ("rows", whole[:rows] + b"\xff\xff\xff\x7f" + whole[rows + 4:])):
        game = unity_game(os.path.join(base, "textmesh-" + name), None)
        with open(os.path.join(game, "Game_Data", "Managed", "Assembly-CSharp.dll"), "wb") as f:
            f.write(data)
        damaged.append(adapter_unity.uses_textmesh(game))
    check("TextMesh: damaged DLLs -> no, without errors", damaged == [False, False])
    text = read_file(adapter_unity.configure(both, "en", "it"))
    check("configure: TextMesh turned on for the game that uses it, once, without IMGUI",
          _section(text, "TextFrameworks").count("EnableTextMesh=True") == 1 and "EnableIMGUI" not in text)
    check("configure: no TextMesh key for the other games", "EnableTextMesh" not in read_file(
        adapter_unity.configure(os.path.join(base, "textmesh-examples"), "en", "it")))


# keys that PatchSmith forces on XUnity: {section: {key: value}} (add new ones here)
GOOGLE_KEYS = {
    "Service": {"Endpoint": "GoogleTranslateV2", "FallbackEndpoint": ""},
    "General": {"Language": "it", "FromLanguage": "en"},
    "Behaviour": {"MaxCharactersPerTranslation": "500", "EnableBatching": "False",
                  # XUnity's debug options always off (point 2: the after-play check turns them back on)
                  "EnableTextPathLogging": "False", "EnableTranslationHelper": "False", "CopyToClipboard": "False"},
}
# with PatchSmith's translator (point 3): no XUnity anti-spam check, texts up to 2500 characters
CUSTOM_KEYS = {"EnableShortDelay": "True", "DisableSpamChecks": "True"}


def test_config_values(base):
    v = adapter_unity._config_values("en", "it")
    check("XUnity with Google: expected keys", v == GOOGLE_KEYS)
    check("XUnity: EnableBatching=False (batched requests to Google fail and double the wait)",
              v["Behaviour"]["EnableBatching"] == "False")
    v = adapter_unity._config_values("en", "it", imgui=True)
    check("XUnity with IMGUI: EnableIMGUI=True", v.get("TextFrameworks") == {"EnableIMGUI": "True"})
    v = adapter_unity._config_values("en", "it", imgui=True, textmesh=True)
    check("XUnity with IMGUI and TextMesh: both keys",
          v.get("TextFrameworks") == {"EnableIMGUI": "True", "EnableTextMesh": "True"})
    url = "http://127.0.0.1:47123/translate"
    v = adapter_unity._config_values("ja", "it", url=url)
    check("XUnity with PatchSmith's translator: CustomTranslate, address, no waits or anti-spam, "
              "long texts, no fallback to Google",
              v["Service"] == {"Endpoint": "CustomTranslate", "FallbackEndpoint": ""}
              and v["Custom"] == dict(CUSTOM_KEYS, Url=url)
              and v["Behaviour"]["MaxCharactersPerTranslation"] == "2500"
              and v["General"] == {"Language": "it", "FromLanguage": "ja"} and "TextFrameworks" not in v)
    v = adapter_unity._config_values("en", "it", google=False)
    check("XUnity without PatchSmith's translator and with Google paused: empty Endpoint (no translator)",
              v["Service"]["Endpoint"] == "" and "Custom" not in v)
    # in the file: all the keys, only once, in their section
    game = os.path.join(base, "config-xunity")
    os.makedirs(game)
    text = read_file(adapter_unity.configure(game, "en", "it", imgui=True, url=url))
    expectations = adapter_unity._config_values("en", "it", imgui=True, url=url)
    check("configure: every key written once in its section", all(
        _section(text, sec).count("%s=%s" % (k, val)) == 1 for sec, keys in expectations.items()
        for k, val in keys.items() if k != "EnableShortDelay"))
    # without PatchSmith's plugin in the game a dialogue written one letter at a time would be asked at every letter
    waits = "EnableShortDelay=False" in _section(text, "Custom")
    plugin = os.path.join(game, *adapter_unity.WRITING_PLUGIN.split("/"))
    os.makedirs(os.path.dirname(plugin))
    open(plugin, "wb").close()
    text = read_file(adapter_unity.configure(game, "en", "it", imgui=True, url=url))
    check("configure: new texts asked almost at once only with PatchSmith's plugin in the game",
          waits and _section(text, "Custom").count("EnableShortDelay=True") == 1 and "Delay=False" not in text)


# --- Unity Localization: bundle CRC ------------------------------------------------------------------

def _catalog(folder, extra):
    """Addressables catalog.json next to the bundle folder; extra: bytes of m_ExtraDataString."""
    write(os.path.join(folder, "catalog.json"), json.dumps({
        "m_LocatorId": "AddressablesMainContentCatalog", "m_InternalIds": [],
        "m_ExtraDataString": base64.b64encode(extra).decode("ascii")}))
    bundle = os.path.join(folder, "StandaloneWindows64", "localization-string-tables-english(en)_assets_all.bundle")
    write(bundle, "")
    return bundle


def test_crc(base):
    options = '{"m_Hash":"8f2c","m_Crc":%d,"m_Timeout":0,"m_ChunkedTransfer":false}'
    with_crc = _catalog(os.path.join(base, "crc-utf16"), b"\x07\x00" + (options % 2737410034).encode("utf-16-le"))
    check("CRC: hash checked (UTF-16, as Unity writes it) -> yes",
              adapter_unity_loc.checked_crc(with_crc) is True)
    odd = _catalog(os.path.join(base, "crc-odd"), b"\x07" + (options % 2737410034).encode("utf-16-le"))
    check("CRC: hash checked also with the UTF-16 text at an odd position -> yes",
              adapter_unity_loc.checked_crc(odd) is True)
    utf8 = _catalog(os.path.join(base, "crc-utf8"), (options % 12345).encode("utf-8"))
    check("CRC: hash checked (plain text) -> yes", adapter_unity_loc.checked_crc(utf8) is True)
    zero = _catalog(os.path.join(base, "crc-zero"), (options % 0).encode("utf-16-le") + (options % 0).encode("utf-8"))
    check("CRC: m_Crc 0 (not checked) -> no", adapter_unity_loc.checked_crc(zero) is False)
    unlabeled = _catalog(os.path.join(base, "crc-no-options"), b"")
    check("CRC: no options -> no", adapter_unity_loc.checked_crc(unlabeled) is False)
    no_live = os.path.join(base, "crc-no-catalog", "StandaloneWindows64", "x.bundle")
    write(no_live, "")
    check("CRC: missing catalog -> unknown (None)", adapter_unity_loc.checked_crc(no_live) is None)
    broken = _catalog(os.path.join(base, "crc-broken"), b"")
    write(os.path.join(base, "crc-broken", "catalog.json"), "{not json")
    check("CRC: unreadable catalog -> unknown (None)", adapter_unity_loc.checked_crc(broken) is None)
    broken_base64 = _catalog(os.path.join(base, "crc-base64"), b"")
    write(os.path.join(base, "crc-base64", "catalog.json"), json.dumps({"m_ExtraDataString": "@@@ not base64 @@@"}))
    check("CRC: extra data not in base64 -> unknown (None)",
              adapter_unity_loc.checked_crc(broken_base64) is None)


# --- number check: '2.5' -----------------------------------------------------------------------------

def test_decimals():
    from patchsmith import corrections
    from patchsmith.project import _to_translate
    check("numbers with k/M/B: '50k' = '50.000', '1.5M' = '1.500.000' (no warning); '5m' is not millions; a "
              "different number says which one",
              not backend.translation_problems("Delivers 50k iridium", "Consegna 50.000 iridio", "it")
              and not corrections.warnings("Delivers 50k iridium\nto win", "Consegna 50.000 iridio\nper vincere")
              and not corrections.warnings("Speed 1.5M", "Velocita' 1.500.000")
              and not corrections.warnings("Run 5m", "Corri 5 metri")
              and corrections.warnings("Delivers 50k iridium", "Consegna 5.000 iridio")
              == ["different numbers from the original (missing 50k; extra 5.000)"])
    check("numbers with symbols and units ('$5k', '+$0,01/s', 'x 2', 'v1.0') are not translated; words are "
              "('2/3 artifact set pieces', 'OK', 'Level 1')",
              not any(_to_translate(t) for t in ("$5k", "+$0,01/s", "x 2", "1920 x 1080", "v1.0", "$200m"))
              and all(_to_translate(t) for t in ("2/3 artifact set pieces", "OK", "Go", "Level 1")))
    try:
        missing_one = backend._numbers_in_words("Wait 2.5 seconds", "Aspetta due secondi e mezzo", "it")
        additional = backend._numbers_in_words("Wait two seconds", "Aspetta 2.5 secondi", "it")
        problems = backend.translation_problems("Wait 2.5 seconds", "Aspetta due secondi e mezzo", "it")
        error = None
    except ValueError as e:  # int('2.5'): One Million Coins stopped here
        missing_one = additional = problems = None
        error = e
    check("'2.5' spelled out: no error, it does not count as a number in words",
              error is None and missing_one is False and additional is False)
    check("'2.5' lost in the translation: rejected as different numbers", problems and "different numbers" in problems)
    check("'2.5' with the Italian decimal comma: good translation",
              not backend.translation_problems("Speed x2.5 for 10 seconds", "Velocità x2,5 per 10 secondi", "it"))
    check("integers in words: still recognized",
              not backend.translation_problems("You have 1 or more mods", "Hai uno o più mod", "it"))
    good = [("Happy 2nd anniversary!", "Buon secondo anniversario!", "it"),  # Dokimon: it stayed in English
            ("1st place", "Prima posizione", "it"), ("The 9th gate", "La nona porta", "it"),
            ("Third floor", "3° piano", "it"),
            ("2nd place for 30 seconds", "Secondo posto per 30 secondi", "it"),
            ("2nd and 3rd round", "Secondo e terzo turno", "it"),
            ("Happy 2nd anniversary!", "Joyeux deuxième anniversaire !", "fr"),
            ("Happy 2nd anniversary!", "¡Feliz segundo aniversario!", "es"),
            ("Happy 2nd anniversary!", "Alles Gute zum zweiten Jubiläum!", "de"),
            ("Happy 2nd anniversary!", "Feliz segundo aniversário!", "pt"),
            ("Buon 2° anniversario!", "Happy second anniversary!", "en")]
    refused = [x for x in good if "different numbers" in backend.translation_problems(*x)]
    check("ordinals in words: '2nd' -> 'secondo' and the other way round, in every language (refused: %s)" % refused,
          not refused)
    bad = [("Happy 2nd anniversary!", "Buon anniversario!", "it"),
           ("Happy 2nd anniversary!", "Buon terzo anniversario!", "it"),
           ("2nd place for 30 seconds", "Posto per 30 secondi", "it"),
           ("Wait a second, then 3", "Aspetta 2 e 3", "it"),
           ("Wait 2 minutes", "Aspetta un secondo", "it"), ("The 9th gate", "La porta non si apre", "it"),
           ("The 2nd wait of one second", "L'attesa di un secondo", "it"), ("Wait a second", "Aspetta 2 minuti", "it"),
           ("2nd: deal 50 damage", "Secondo: infliggi danni", "it")]
    accepted = [x for x in bad if "different numbers" not in backend.translation_problems(*x)]
    check("ordinals in words: a lost or changed number is still refused (accepted: %s)" % accepted, not accepted)
    good = [('The note reads "It\'s 8pm somewhere!"', 'La nota dice "Sono le 20:00 da qualche parte!"', "it"),
            ("Open from 9am to 5:30 PM", "Aperto dalle 9:00 alle 17.30", "it"),
            ("Meet me at 8 p.m.", "Vediamoci alle 20", "it"),
            ("Open from 8 to 10pm", "Aperto dalle 20:00 alle 22:00", "it"),
            ("Open 11-1pm", "Aperto 11:00-13:00", "it"), ("Vediamoci alle 12", "See you at noon", "en"),
            ("At noon, not at midnight", "Alle 12:00, non a mezzanotte", "it"),
            ("Open 24/7", "Aperto 24 ore su 24, 7 giorni su 7", "it"),
            ("Closes at 12am", "Chiude a mezzanotte", "it"), ("Closes at 12:00 AM", "Chiude alle 00:00", "it"),
            ("Lunch at 12pm", "Pranzo a mezzogiorno", "it"), ("Opens at 8:00", "Apre alle 8", "it"),
            ("It's 8pm", "Sono le 8:00 di sera", "it"), ("Deal 20 damage at 8pm", "Infliggi 20 danni alle 20:00", "it"),
            ("8pm, 2nd floor, 1 or more", "Ore 20:00, secondo piano, uno o più", "it"),
            ("Open until 8:30pm", "Ouvert jusqu'à 20h30", "fr"), ("Open until 8pm", "Bis 20 Uhr geöffnet", "de"),
            ("Aperto fino alle 20:30", "Open until 8:30 PM", "en"),
            ("Open until 8pm", "Открыто до 20:00", "ru")]
    refused = [x for x in good if "different numbers" in backend.translation_problems(*x)]
    check("times written in another way: '8pm' -> '20:00', 'alle 20', '12am' -> 'mezzanotte' (refused: %s)" % refused,
          not refused and not corrections.warnings("Open until 8:30pm", "Aperto fino alle 20.30"))
    bad = [("It's 8pm", "Sono le 8:00", "it"), ("It's 8am", "Sono le 20:00", "it"), ("It's 8pm", "Sono le 21:00", "it"),
           ("It's 8:30pm", "Sono le 20:00", "it"), ("It's 8pm", "È tardi", "it"),
           ("Closes at 12am", "Chiude alle 12:00", "it"), ("It's 8am", "It's 8:00 PM", "en"),
           ("Open from 8 to 10pm", "Aperto dalle 8:00 alle 22:00", "it"), ("Open 24/7", "Aperto 7 giorni", "it"),
           ("Open 24/7, 7 coins", "Aperto 24 ore su 24", "it"), ("Meet me at noon", "Vediamoci alle 13:00", "it"),
           ("Deal 20 damage at 8pm", "Infliggi danni alle 20:00", "it"), ("8pm: 20% off", "Sconto del 20%", "it"),
           ("Heal 8", "Cura 20", "it"), ("I am 8 today", "Oggi compio 20 anni", "it")]
    accepted = [x for x in bad if "different numbers" not in backend.translation_problems(*x)]
    check("times written in another way: a different time or a lost number is still refused (accepted: %s)" % accepted,
          not accepted)


def _refused(pairs):
    """The pairs 'original|translation|language' refused because of their numbers."""
    lines = [x.strip() for x in pairs.strip().split("\n")]
    return [x for x in lines if "different numbers" in backend.translation_problems(*x.split("|"))], lines


def test_numbers():
    """The same number written in another way is right: ideograms, words, millions."""
    from patchsmith import corrections
    refused, _ = _refused("""第五章　月の神殿|Capitolo 5: Il tempio della luna|it
        第三章　砂漠の都|Chapter 3: The Desert City|en
        一日目|Giorno 1|it
        体力を五十回復する。|Ripristina 50 punti vita.|it
        恢复五十点体力。|Restore 50 points of stamina.|en
        宿代は一泊百円です。|The lodging costs 100 yen per night.|en
        千枚の金貨|1.000 monete d'oro|it
        十二個のリンゴ|12 mele|it
        二〇二七年|Anno 2027|it
        二三日待て|Aspetta 2 o 3 giorni|it
        今天是两点|Sono le 2|it
        세 개의 열쇠|3 chiavi|it
        Три ключа|3 chiavi|it
        Ten thousand soldiers|1万人の兵士|ja
        Twenty years ago|20年前|ja
        One hundred and five coins|105 monete|it""")
    check("a number in words or ideograms in the original: in digits in the translation (refused: %s)" % refused,
          not refused)
    refused, _ = _refused("""一緒に行こう。|Andiamo insieme.|it
        十分だ。|È abbastanza.|it
        三日月の夜|Notte di luna crescente|it
        千夏と話す|Parla con Chinatsu|it
        万里の長城|La Grande Muraglia|it
        三日後に戻ってこい。|Torna tra tre giorni.|it""")
    check("ideograms of numbers that are not numbers: never required (refused: %s)" % refused, not refused)
    refused, _ = _refused("""船は1万円で買える。|La nave costa 10.000 yen.|it
        船は1万円で買える。|La nave costa diecimila yen.|it
        船は1万円で買える。|La nave costa 10mila yen.|it
        報酬は300万ゴールドだ。|La ricompensa è di 3 milioni d'oro.|it
        奖励是300万金币。|The reward is 3,000,000 gold.|en
        敌人超过2万。|I nemici sono più di ventimila.|it
        賞金：5万G|Prize money: 50K G|en
        1万5千円|15.000 yen|it
        1.5万円|15.000 yen|it
        １０万円|100.000 yen|it
        1億2345万6789人|123.456.789 persone|it
        3億円|300 millions de yens|fr
        3千万円|30 Millionen Yen|de
        5만 골드|50,000 gold|en
        10,000 gold|1만 골드|ko
        3 million gold|300万金币|zh-CN
        3 million gold|3 миллиона золотых|ru
        3 billion stars|3 mil millones de estrellas|es
        10,000 gold|10 тысяч золотых|ru
        10,000 gold|десять тысяч золотых|ru
        50k gold|50 mila monete|it
        1,000,000 gold|un milione di monete|it
        2.3M gold|2.300.000 monete|it
        1000 coins|Mille monete|it
        30兆円|30兆日元|zh-CN
        3조|Team 3|en""")
    check("thousands, 万, 억 and millions are worked out on both sides (refused: %s)" % refused, not refused)
    refused, _ = _refused("""Chapter 4|第四章|zh-CN
        Chapter 12|第十二章|ja
        Day 1: a new start|第一天：新的开始|zh-CN
        Day 1|初日|ja
        We met 2 years ago|我们两年前见过面|zh-CN
        Find 10 herbs|薬草を十個見つけろ|ja
        Collect 3 keys|鍵をみっつ集めろ|ja
        10,000 gold|一万金币|zh-CN
        Collect 3 keys|열쇠 세 개를 모으세요|ko
        Collect 3 keys|Собери три ключа|ru
        Find 2 torches|Знайди два смолоскипи|uk
        Collect 3 keys|Zbierz trzy klucze|pl
        Collect 3 keys|Seber tři klíče|cs
        Collect 3 keys|Üç anahtar topla|tr
        Find 2 torches|Zoek twee fakkels|nl
        Find 2 torches|ابحث عن مشعلين|ar
        1 or more mods|un ou plusieurs mods|fr""")
    check("a small number in digits: in words in every language (refused: %s)" % refused, not refused)
    refused, _ = _refused("""Day 1|Primo giorno|it
        Chapter 4: The Fall|Capitolo quarto: la caduta|it
        Level 7 reached!|Settimo livello raggiunto!|it
        Day 1|День первый|ru
        Day 2|Другий день|uk
        Day 3|Dzień trzeci|pl
        Day 2|Druhý den|cs
        Day 3|Üçüncü gün|tr
        2階の鍵|Chiave del secondo piano|it
        第1章|Chapter One|en
        First day|Giorno 1|it
        Third floor|Piano 3|it""")
    check("places in a sequence: 'Day 1' -> 'Primo giorno' and the other way round (refused: %s)" % refused,
          not refused)
    refused, pairs = _refused("""1万円|Costa 1 yen|it
        1万円|Costa 1.000 yen|it
        300万円|300 yen|it
        5만 골드|5 gold|en
        10,000 gold|1千金币|zh-CN
        10,000 gold|dieci monete|it
        3 million gold|3 monete d'oro|it
        3 million gold|3万金币|zh-CN
        3 million gold|3 миллиарда золотых|ru
        1000 coins|100 monete|it
        1000 coins|Monete|it
        Ten thousand soldiers|1.000 soldati|it
        Twenty-five coins|20 monete|it
        第五章|Capitolo 6|it
        五十回復|Ripristina 15|it
        五十回復|Ripristina 5|it
        三日後|Tra 4 giorni|it
        一緒に行こう。|Andiamo in 2.|it
        Chapter 12|第二章|zh-CN
        Chapter 4|第五章|zh-CN
        Collect 3 keys|收集钥匙|zh-CN
        Only 1 left|我们一起走|zh-CN
        Collect 3 keys|Собери два ключа|ru
        Collect 3 keys|Собери ключи|ru
        20 keys|Два ключа|ru
        Two keys and 2 doors|Due chiavi e porte|it
        Turn 2 knobs|Gira la seconda manopola|it
        Level 5-3|Quinto livello|it""")
    accepted = [x for x in pairs if x not in refused]
    check("a number changed, lost or invented is still refused (accepted: %s)" % accepted, not accepted)
    refused, pairs = _refused("""Deal 5 damage|Richt 50 schade aan|nl
        Deal 15 damage|Richt schade aan|nl
        2 keys and 3 doors|Sleutels en deuren|nl
        2 keys|4 sleutels|nl
        Pay $5|Betaal|nl
        5% more damage|Meer schade|nl
        +5 damage|Schade|nl
        Version 1.5|Versie|nl
        Open until 5:30|Open tot laat|nl
        Meet at 23:10|Ci vediamo alle 23:50|it
        v1.0.2|v1.0.3|it
        01/02/2027|01/03/2027|it
        Price: 9.99|Prezzo: 9|it
        Code 4521|Codice 4512|it""")
    accepted = [x for x in pairs if x not in refused]
    check("prices, percentages, versions, times, dates and codes, also in a language whose words are not known "
          "(accepted: %s)" % accepted, not accepted)
    refused, _ = _refused("""Seit 2019 bin ich hier.|Sono qui dal 2019.|it
        Ich weiß, dass ich erst 18 bin.|I know that I'm only 18.|en
        5 bin altın|5.000 monete d'oro|it""")
    check("the German 'bin' after a number is not the Turkish thousand (refused: %s)" % refused, not refused
          and _refused("5 bin altın|5 monete d'oro|it")[0]
          and corrections.warnings("Seit 2019 bin ich 2 Jahre hier.", "Sono qui dal 2019.")
          == ["different numbers from the original (missing 2)"])
    refused, _ = _refused("""The cave is 5 km away|洞穴在5千米外|zh-CN
        It weighs 50 kg|重50千克|zh-CN
        时速100千米|100 km/h|it
        功率3千瓦|Potenza: 3 kW|it
        5千米ドル|5.000 dollari|it
        3千克拉|3.000 carati|it
        3千人|3.000 persone|it""")
    check("the Chinese kilometers and kilograms are not thousands (refused: %s)" % refused, not refused
          and _refused("重50千克|Pesa 500 kg|it")[0])
    refused, _ = _refused("""Chapter 2 Mila's Secret|Capitolo 2: Il segreto di Mila|it
        Chapter 2 Mio's Secret|第2章 澪の秘密|ja
        It is worth 5 mil!|Vale 5 milioni!|it
        Cuesta 5 mil|Costa 5.000 monete|it""")
    check("people called Mila and Mio, and the English 'mil' (refused: %s)" % refused, not refused
          and _refused("It is worth 5 mil!|Vale 5!|it")[0])
    start = time.time()
    _refused("You have 3 keys|Hai 3 chiavi %s|it\nNo 1 万|%s|it\n%s|1|ru" % ("1" * 3000, "012" * 1000, "9" * 5000))
    check("a translator stuck on a digit does not stop the check (%.1f s)" % (time.time() - start),
          time.time() - start < 5)
    check("'Fix translations' agrees with the check, and says which number is missing",
          not corrections.warnings("Collect 3 keys", "Собери три ключа", (), "ru")
          and not corrections.warnings("1万円", "10.000 yen")
          and corrections.warnings("1万円", "1 yen") == ["different numbers from the original (missing 1万; extra 1)"]
          and corrections.warnings("3 million gold", "3 monete")
          == ["different numbers from the original (missing 3 million; extra 3)"])


def test_turkish_capitals():
    from patchsmith import glossary
    check("Turkish: the capital of 'i' is 'İ', and the small one of 'I' is 'ı', only in Turkish and Azerbaijani",
          project.capitalize_like("Cancel", "iptal", "tr") == "İptal"
          and project.capitalize_like("Cancel", "iptal", "az") == "İptal"
          and project.capitalize_like("Island", "isola", "it") == "Isola"
          and project.capitalize_like("Light", "ışık", "tr") == "Işık"
          and project.capitalize_like("iPhone", "iPhone", "tr", ("iPhone",)) == "iPhone"
          and backend.Local._clean(None, "İptal et", "cancel it", "tr") == "iptal et"
          and backend.Local._clean(None, "Işığı aç", "light it", "tr") == "ışığı aç"
          and backend.Local._clean(None, "Il mare", "the sea", "it") == "il mare")
    terms = glossary.Glossary({"cancel": "iptal"}, dest="tr")
    check("Turkish: also for the terms of the glossary", terms.exact("Cancel") == "İptal"
          and terms.exact("CANCEL") == "İPTAL" and glossary.Glossary({"island": "isola"}).exact("ISLAND") == "ISOLA")


# --- web games: key names -----------------------------------------------------------------------------

def _js_function(source, name):
    """The text of 'function name(...) {...}' (braces counted: in the injector's functions there are none inside
    strings)."""
    start = source.index("function %s(" % name)
    level, i = 0, source.index("{", start)
    while True:
        if source[i] == "{":
            level += 1
        elif source[i] == "}":
            level -= 1
            if level == 0:
                return source[start:i + 1]
        i += 1


def _node():
    located = shutil.which("node")
    if located:
        return located
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base and os.path.exists(os.path.join(base, "nodejs", "node.exe")):
            return os.path.join(base, "nodejs", "node.exe")
    return None


def test_keys(base):
    source = read_file(os.path.join(os.path.dirname(adapter_webui.__file__), "injector.js"))
    classes = re.search(r"var KEY_CLASSES = (\[[^\]]*\]);", source)
    check("injector: key classes 'key' and 'kbd'",
              classes and {"key", "kbd"} <= set(json.loads(classes.group(1))))
    context = _js_function(source, "keyContext")
    tree_node = "\n".join(_js_function(source, name) for name in (
        "textNode", "oneNode", "gameText", "writeNode", "fixed", "runOf", "textBeside"))
    check("injector: <kbd> and key classes up to the grandparent",
              'nodeName === "KBD"' in context and "KEY_CLASSES" in context and "i < 3" in context)
    check("injector: a text inside a key stays in the original", "keyContext(p)" in tree_node and
          "!fixed(n.parentNode)" in tree_node and "fixed(p) ? []" in tree_node)
    check("Delete, Enter, Space, Home stay translatable (elsewhere they are interface words)",
              all(adapter_webui.is_ui_text(t) for t in ("Delete", "Enter", "Space", "Home")))
    check("Esc, Ctrl, Shift, F5: never translated",
              not any(adapter_webui.is_ui_text(t) for t in ("Esc", "Ctrl", "Shift", "F5")))

    node = _node()
    if not node:
        print("(node.js not found: the injector is checked only in the code)")
        return
    ignore = re.search(r"var IGNORE = \{[^}]*\};", source).group(0)
    script = "\n".join([
        'var map = new Map([["Delete", "Elimina"], ["Start Game", "Inizia partita"]]);',
        "var writtenText = new WeakMap(), RPGMAKER = false, MAX_RUN = 40;", ignore, classes.group(0),
        _js_function(source, "translate"), context, tree_node,
        "function el(name, classes, parent) { return {nodeType: 1, nodeName: name, parentNode: parent || null,",
        "  isContentEditable: false, hasAttribute: function () { return true; },",
        "  classList: {contains: function (c) { return classes.indexOf(c) >= 0; }}}; }",
        "function probe(text, parent) { var n = {nodeType: 3, nodeValue: text, parentNode: parent}; textNode(n);",
        "  return n.nodeValue; }",
        'var body = el("BODY", []);',
        "console.log(JSON.stringify({",
        '  kbd: probe("Delete", el("KBD", [], body)),',
        '  key_class: probe("Delete", el("SPAN", ["key"], body)),',
        '  inside_kbd: probe("Delete", el("B", [], el("KBD", [], body))),',
        '  button: probe("Delete", el("BUTTON", [], body)),',
        '  similar_class: probe("Delete", el("SPAN", ["keyboard-help"], body)),',
        '  menu: probe("Start Game", el("BUTTON", [], body))}));',
    ])
    path = os.path.join(base, "keys.js")
    write(path, script)
    r = subprocess.run([node, path], capture_output=True, timeout=60)
    try:
        outcome = json.loads(r.stdout.decode("utf-8"))
    except ValueError:
        outcome = {}
        print("   node:", r.stderr.decode("utf-8", "replace")[-500:])
    check("injector (node): 'Delete' in <kbd>, in class=\"key\" and inside a <kbd> stays in the original",
              (outcome.get("kbd"), outcome.get("key_class"), outcome.get("inside_kbd")) == ("Delete",) * 3)
    check("injector (node): 'Delete' on a button or in a merely similar class is translated",
              (outcome.get("button"), outcome.get("similar_class"), outcome.get("menu"))
              == ("Elimina", "Elimina", "Inizia partita"))


# --- real logs for the after-play check ---------------------------------------------------------------

# file -> signals it must contain (regular expressions)
EXPECTED_SIGNALS = {
    "unity-player.log": [r"Mono path\[0\] = '.+_Data/Managed'", r"Chainloader startup complete",
                         r"Loading \[Patchsmith traduttore locale", r"Initialize engine version: 6000\."],
    "unity-player-google-error.log": [r"NullReferenceException", r"GoogleTranslateEndpointV2",
                                       r"\[Error  :XUnity\.AutoTranslator\] Failed: 'MASTER'"],
    "unity-crash-player.log": [r"^Crash!!!$", r"Application:\.cctor", r"GameObject:AddComponent",
                               r"BepInEx\.Bootstrap\.Chainloader:Start", r"Mono path\[0\]"],
    "bepinex-logoutput.log": [r"Chainloader startup complete", r"Loading \[XUnity Auto Translator"],
    # LogOutput.log of the session that ended in the crash: BepInEx started but never reached "startup complete"
    "bepinex-logoutput-crash.log": [r"Chainloader started", r"Loading \[XUnity Auto Translator",
                                    r"\A(?![\s\S]*startup complete)"],
    "xunity-service.log": [r"in ascolto su http://127\.0\.0\.1:\d+/translate \(gioco: ",
                            r"! traduzione interrotta", r"Il gioco si e' chiuso"],
    "unreal-dds.log": [r"Mounting pak file .*zz_Patchsmith_it_999_P\.pak",
                       r"Overriding language with game user settings language configuration option \(en\)"],
    # characters the TextMeshPro fonts lack (also outside the basic plane), IL2CPP game without "Mono path"
    "unity-tmp-missing-chars.log": [r"Unicode value \\u00D9 was not found in the \[slkscr\] font asset",
                                         r"Unicode value \\U0001F41A was not found", r"Discovering subsystems at path",
                                         r"\A(?![\s\S]*Mono path)"],
}
# personal data that must not be there: user name in paths, PC name, hardware data
PERSONAL = re.compile(r"Users[\\/](?!giocatore[\\/])|UserName: '(?!giocatore')|DESKTOP-|LogInit: (User|Computer):|"
                       r"VRAM:|Renderer:|7656119\d{10}", re.I)


def test_signals():
    present = sorted(f for f in os.listdir(SIGNALS) if f.endswith(".log"))
    check("real logs: all present", present == sorted(EXPECTED_SIGNALS))
    for name, expected_list in EXPECTED_SIGNALS.items():
        try:
            text = read_file(os.path.join(SIGNALS, name))
        except OSError:
            text = ""
        missing = [a for a in expected_list if not re.search(a, text, re.M)]
        check("%s: signals present%s" % (name, " (missing: %s)" % missing if missing else ""), not missing)
        personal = PERSONAL.findall(text)
        check("%s: anonymous%s" % (name, " (found: %s)" % personal[:3] if personal else ""),
                  text and not personal)
    # the other real signals of the after-play check: Windows event log entries and the translator's journal
    for name in ("event-crash-1000.xml", "event-crash-1026.xml", "journal-requests.jsonl"):
        try:
            with open(os.path.join(SIGNALS, name), "rb") as f:
                text = f.read().decode("utf-8", "replace")
        except OSError:
            text = ""
        personal = PERSONAL.findall(text) + re.findall(r"S-1-5-21-[\d-]+", text)
        check("%s: present and anonymous%s" % (name, " (found: %s)" % personal[:3] if personal else ""),
                  text and not personal)


def test_https(base):
    """github.com refused with Python 3.11 (OpenSSL 1.1.1): "unable to get issuer certificate", because of a copy of
    USERTrust ECC signed by AAA Certificate Services among the Windows intermediate certificates. The context of
    PatchSmith's connections accepts the chain as soon as it reaches a Windows certificate (as Python 3.13+), and
    still checks names and certificates; the downloads and the online translators use it."""
    import ssl
    import urllib.request
    from patchsmith import components, ollama, system
    context = system.https_context()
    check("HTTPS: certificates and host name checked, chain accepted at a certificate of Windows (partial chain)",
          context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
          and context.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN and system.https_context() is context)

    used = []

    class Stop(Exception):
        pass

    def urlopen(*_a, **k):
        used.append(k.get("context"))
        raise Stop()

    real, real_folder, real_catalog = urllib.request.urlopen, components.FOLDER, components.CATALOG
    urllib.request.urlopen = urlopen
    components.FOLDER = os.path.join(base, "components")
    components.CATALOG = {"x": {"url": "https://example.invalid/x.zip", "file": "x.zip", "size": 10, "sha256": "0"}}
    try:
        for call in (lambda: components.obtain("x", lambda _m: None),
                     lambda: backend._default_opener(urllib.request.Request("https://example.invalid/"), 5),
                     lambda: ollama._download_zip(os.path.join(base, "ollama.zip.part"), lambda _m: None)):
            try:
                call()
            except Stop:
                pass
    finally:
        urllib.request.urlopen, components.FOLDER, components.CATALOG = real, real_folder, real_catalog
    check("HTTPS: components, online translators and Ollama's download use that context",
          len(used) == 3 and all(c is context for c in used))


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")  # none of these tests should write data, to be safe
    test_entrypoint(base)
    test_imgui(base)
    test_textmesh(base)
    test_config_values(base)
    test_crc(base)
    test_decimals()
    test_numbers()
    test_turkish_capitals()
    test_keys(base)
    test_signals()
    test_https(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
