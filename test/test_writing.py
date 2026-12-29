"""Tests of the languages that Unity cannot write by itself (Arabic, Hebrew, Hindi), without games or downloads:
- PatchsmithShaping.cs: the forms of the Arabic letters, the order, the tags, the new lines, the Hindi i;
- PatchsmithWriting.cs inside a small copy of XUnity's logic, with fake text components (TextMesh Pro, the old Text);
  both are compiled with Windows' csc, as PatchSmith does in the games;
- the plugin put into the game and removed, the games translated in their own tables, the after-play check.

Usage: python -I test/test_writing.py <empty_temp_folder>
"""
import json
import os
import shutil
import string
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_unity, checks, components, outcome, scan  # noqa: E402
from patchsmith import auto as automatic, backend  # noqa: E402
import fake_unity as fake  # noqa: E402
import test_unity  # noqa: E402

OUTCOMES = []
SHAPING = adapter_unity.WRITING_SOURCES[1]
FRAMEWORK = os.path.dirname(adapter_unity._csc() or "")


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def compile_cs(out, sources, *options):
    r = subprocess.run([adapter_unity._csc(), "-nologo", "-warn:4", "-out:" + out] + list(options) + sources,
                       capture_output=True)
    text = r.stdout.decode("utf-8", "replace")
    if r.returncode or "warning" in text:
        print(text)
    return r.returncode == 0 and "warning" not in text


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# --- the texts ------------------------------------------------------------------------------------------------

HARNESS = """
using System; using System.IO; using System.Text;
static class Harness
{
    static void Main()
    {
        TextReader r = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        TextWriter w = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
        string line;
        while ((line = r.ReadLine()) != null)
        {
            int tab = line.IndexOf('\\t');
            string how = line.Substring(0, tab), s = line.Substring(tab + 1).Replace("\\\\n", "\\n"), o;
            if (how == "right") o = PatchsmithShaping.ForRightToLeft(s);
            else if (how == "left") o = PatchsmithShaping.ForLeftToRight(s, null, 0);
            else if (how == "hindi") o = PatchsmithShaping.Hindi(s);
            else if (how == "what") o = PatchsmithShaping.NeedsWork(s) + " " + PatchsmithShaping.RightToLeft(s) + " "
                + PatchsmithShaping.Mostly(s);
            else o = PatchsmithShaping.ForLeftToRight(s, delegate(string p) { return p.Length; }, int.Parse(how));
            w.Write(o.Replace("\\n", "\\\\n") + "\\n");
        }
        w.Flush();
    }
}
"""


def test_texts(base):
    exe = os.path.join(base, "shaping.exe")
    if not compile_cs(exe, [write(os.path.join(base, "Harness.cs"), HARNESS), SHAPING]):
        check("PatchsmithShaping.cs compiles without warnings", False)
        return

    def run(how, *texts):
        r = subprocess.run([exe], input="".join("%s\t%s\n" % (how, t) for t in texts).encode("utf-8"),
                           capture_output=True)
        return r.stdout.decode("utf-8").split("\n")[:-1]

    words = ["السلام عليكم", "لا إله", "بيبي", "جزء", "مؤسسة", "مـمـ", "پیچ گ ڤ", "الآن", "ملأ"]
    shaped = run("right", *words)
    check("Arabic: every letter has a form ready to be drawn, and it is still the same text",
          [unicodedata.normalize("NFKC", s) for s in shaped] == words
          and not any("\u0621" <= c <= "\u063a" or "\u0641" <= c <= "\u064a" for s in shaped for c in s))
    check("Arabic: forms at the start, in the middle, at the end and alone (beh yeh beh yeh), hamza joins nothing",
          shaped[2] == "\ufe91\ufef4\ufe92\ufef2" and shaped[3] == "\ufe9f\ufeb0\ufe80")
    check("Arabic: lam and alef become one letter, alone and after another one",
          shaped[1].startswith("\ufefb ") and shaped[0][3] == "\ufefc" and shaped[7] == "\ufe8d\ufef5\ufee5"
          and shaped[8] == "\ufee3\ufef8")
    check("Arabic: the vowel signs are left out", run("right", "شكراً") == run("right", "شكرا"))

    cases = {
        "שלום": "םולש",
        "רמה 12: +5 כוח (מקסימום)": "(םומיסקמ) חוכ +5 :12 המר",
        "המשחק Dokimon Quest חדש!": "!שדח Dokimon Quest קחשמה",
        "Dokimon (Quest) הוא משחק": "קחשמ אוה Dokimon (Quest)",
        "10-20 שניות, 12:30, 1.5%": "1.5% ,12:30 ,תוינש 10-20",
        "לחץ [E] כדי": "ידכ [E] ץחל",
        "שורה אחת\\nDokimon Quest!\\nשתיים": "תחא הרוש\\nDokimon Quest!\\nםייתש",
        "שָׁלוֹם": "םולש",
    }
    got = run("left", *cases)
    check("Hebrew: from right to left, numbers, names and brackets keep their direction (%s)"
          % [g for g, e in zip(got, cases.values()) if g != e], got == list(cases.values()))
    check("for a component that draws from right to left only what goes the other way is turned",
          run("right", "המשחק Dokimon Quest חדש (12)") == ["המשחק tseuQ nomikoD חדש )21("])
    tags = {
        "<color=red>שלום</color> עולם": "םלוע <color=red>םולש</color>",
        "אבג <b>HP <color=red>+5</color></b> דה": "הד <b>HP <color=red>+5</color></b> גבא",
        "<size=50%>אב גד": "<size=50%>דג בא</size>",
        "</b>אב": "בא",
        "<Settings> אב": "בא <Settings>",
        "אב <sprite=3> גד": "דג <sprite=3> בא",
        "<wave>אב</wave> גד": "דג <wave>בא</wave>",
    }
    got = run("left", *tags)
    check("the tags go on covering the same letters (%s)" % [g for g, e in zip(got, tags.values()) if g != e],
          got == list(tags.values()))
    check("the tags, from right to left too",
          run("right", "אבג <b>HP <color=red>+5</color></b> דה")
          == ["אבג <b><color=red>5+</color> PH</b> דה"])
    check("a component that cannot go to a new line from right to left: the lines are divided before",
          run("10", "אחת שתיים שלוש ארבע חמש", "אבגדהוזחטיכלמנ אב", "אב")
          == ["םייתש תחא\\nעברא שולש\\nשמח", "נמלכיטחזוהדגבא\\nבא", "בא"])
    hindi = ["कि", "वैश्विक", "स्थिति", "ज़िंदगी", "नई शुरुआत"]
    check("Hindi: the i goes before its consonant (after the sign that joins the group), the rest stays",
          run("hindi", *hindi) == ["\u093f\u0915", "\u0935\u0948\u0936\u094d\u093f\u0935\u0915",
                                   "\u0938\u094d\u093f\u0925\u093f\u0924",
                                   "\u093f\u091c\u093c\u0902\u0926\u0917\u0940", hindi[4]])
    check("which texts are prepared: not the ones in other alphabets, nor those already prepared by the game",
          run("what", "Hello, 12!", "שלום", "\ufeb3\ufefc\ufee1", "कि", "the word שלום here", "Привет 世界")
          == ["False False False", "True True True", "False True True", "True False True", "True True False",
              "False False False"])


# --- the plugin, in a small copy of XUnity -------------------------------------------------------------------------

BEPINEX = """
using System;
[assembly: System.Reflection.AssemblyVersion("5.4.0.0")]
namespace BepInEx
{
    public class BepInPlugin : Attribute { public BepInPlugin(string guid, string name, string version) { } }
    public class BepInDependency : Attribute { public BepInDependency(string guid) { } }
    public class Log
    {
        public void LogInfo(object o) { Console.WriteLine("info: " + o); }
        public void LogWarning(object o) { Console.WriteLine("warning: " + o); }
    }
    public class BaseUnityPlugin { protected Log Logger = new Log(); }
}
namespace BepInEx.Unity.IL2CPP
{
    public abstract class BasePlugin { public BepInEx.Log Log = new BepInEx.Log(); public abstract void Load(); }
}
"""
HARMONY = """
using System; using System.Collections.Generic; using System.Reflection;
namespace HarmonyLib
{
    public class HarmonyMethod { public MethodInfo Method; public HarmonyMethod(MethodInfo m) { Method = m; } }
    public class Harmony
    {
        public static Dictionary<string, MethodInfo> Prefixes = new Dictionary<string, MethodInfo>();
        public Harmony(string id) { }
        public MethodInfo Patch(MethodBase original, HarmonyMethod prefix = null, HarmonyMethod postfix = null)
        {
            Prefixes[original.Name] = prefix.Method;
            return null;
        }
    }
    public static class AccessTools
    {
        public static Type TypeByName(string name)
        {
            foreach (Assembly a in AppDomain.CurrentDomain.GetAssemblies())
                if (a.GetType(name) != null) return a.GetType(name);
            return null;
        }
    }
}
"""
# XUnity's methods that the plugin changes, with the same names and parameters; Run does what Harmony does
GAME = """
using System; using System.IO; using System.Reflection; using System.Text; using System.Collections.Generic;
using HarmonyLib;
namespace UnityEngine
{
    public struct Vector2 { public float x, y; }
    public struct Rect { public float width { get { return 10; } } }
    public class RectTransform { public Rect rect { get { return new Rect(); } } }
}
namespace UnityEngine.UI
{
    public enum Wrap { Wrap, Overflow }
    public class Settings { }
    public class Generator { public float GetPreferredWidth(string s, Settings how) { return s.Length * 2; } }
    public class Graphic
    {
        public RectTransform rectTransform { get { return new RectTransform(); } }
    }
    public class Text : Graphic
    {
        public string text { get; set; }
        public Wrap horizontalOverflow { get; set; }
        public Generator cachedTextGeneratorForLayout { get { return new Generator(); } }
        public float pixelsPerUnit { get { return 2; } }
        public Settings GetGenerationSettings(Vector2 size) { return new Settings(); }
    }
}
namespace TMPro
{
    public class TMP_Text
    {
        public TMP_Text() { enableKerning = true; }
        public virtual string text { get; set; }
        public bool isRightToLeftText { get; set; }
        public bool enableKerning { get; set; }
    }
    public class TextMeshProUGUI : TMP_Text { public override string text { get; set; } }
}
namespace XUnity.AutoTranslator.Plugin.Core
{
    class TextTranslationInfo
    {
        public string OriginalText { get; set; }
        public string TranslatedText { get; set; }
        public bool IsTranslated { get; set; }
    }
    class AutoTranslationPlugin
    {
        public Dictionary<string, string> Cache = new Dictionary<string, string>();
        public List<string> Asked = new List<string>();

        object Run(string name, object result, params object[] all)  // {name, value, name, value...}
        {
            MethodInfo prefix = Harmony.Prefixes[name];
            ParameterInfo[] ps = prefix.GetParameters();
            object[] given = new object[ps.Length];
            for (int i = 0; i < ps.Length; i++)
            {
                if (ps[i].Name == "__instance") given[i] = this;
                for (int k = 0; k < all.Length; k += 2)
                    if (ps[i].Name == (string)all[k]) given[i] = all[k + 1];
            }
            object goOn = prefix.Invoke(null, given);
            for (int i = 0; i < ps.Length; i++)
                for (int k = 0; k < all.Length; k += 2)
                    if (ps[i].ParameterType.IsByRef && ps[i].Name == (string)all[k]) all[k + 1] = given[i];
            return goOn;
        }
        internal void SetTranslatedText(object ui, string translatedText, string originalText, TextTranslationInfo info)
        {
            object[] a = { "ui", ui, "translatedText", translatedText, "originalText", originalText, "info", info };
            Run("SetTranslatedText", null, a);
            info.IsTranslated = true;
            info.TranslatedText = (string)a[3];
            SetText(ui, info.TranslatedText, true, originalText, info);
        }
        private void SetText(object ui, string text, bool isTranslated, string originalText, TextTranslationInfo info)
        {
            Run("SetText", null, "ui", ui, "text", text, "isTranslated", isTranslated, "originalText", originalText,
                "info", info);
            ui.GetType().GetProperty("text").SetValue(ui, text, null);
        }
        private string TranslateOrQueueWebJob(object ui, string text, bool ignoreComponentState,
            TextTranslationInfo info)
        {
            if (!(bool)Run("TranslateOrQueueWebJob", null, "ui", ui, "text", text, "info", info, "__result", null))
                return null;
            text = (string)ui.GetType().GetProperty("text").GetValue(ui, null);
            if (info.IsTranslated && text == info.TranslatedText) return null;
            info.IsTranslated = false;
            info.TranslatedText = null;
            info.OriginalText = text;
            string found;
            if (Cache.TryGetValue(text, out found)) SetTranslatedText(ui, found, text, info);
            else Asked.Add(text);
            return found;
        }
        public void Game(object ui, string text, TextTranslationInfo info)
        {
            if (text != null) ui.GetType().GetProperty("text").SetValue(ui, text, null);
            TranslateOrQueueWebJob(ui, null, true, info);
        }
        public void Original(object ui, TextTranslationInfo info) { SetText(ui, info.OriginalText, false, null, info); }
    }
    static class Program
    {
        static TextWriter w;
        static string kerning = "";
        static void Show(string what, object ui)
        {
            TMPro.TMP_Text t = ui as TMPro.TMP_Text;
            w.WriteLine(what + "|" + ((string)ui.GetType().GetProperty("text").GetValue(ui, null)).Replace("\\n", "/")
                + "|" + (t != null && t.isRightToLeftText));
            kerning += t == null ? "" : t.enableKerning ? "1" : "0";
        }
        static void Main()
        {
            w = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
            Console.SetOut(w);
            object mine = Activator.CreateInstance(typeof(PatchsmithWriting));
            MethodInfo start = mine.GetType().GetMethod("Awake", BindingFlags.Instance | BindingFlags.NonPublic)
                ?? mine.GetType().GetMethod("Load");
            start.Invoke(mine, null);
            AutoTranslationPlugin x = new AutoTranslationPlugin();
            x.Cache["New game 7"] = "\\u05DE\\u05E9\\u05D7\\u05E7 \\u05D7\\u05D3\\u05E9 12";
            x.Cache["Start"] = "\\u0915\\u093F";
            x.Cache["OK"] = "OK";
            object a = new TMPro.TextMeshProUGUI(), b = new TMPro.TextMeshProUGUI(), old = new UnityEngine.UI.Text();
            TextTranslationInfo ia = new TextTranslationInfo(), ib = new TextTranslationInfo(),
                io = new TextTranslationInfo();
            x.Game(a, "New game 7", ia); Show("translated", a);
            x.Game(a, null, ia); Show("shown again", a);
            x.Game(b, ((TMPro.TMP_Text)a).text, ib); Show("copied by the game", b);
            x.Original(a, ia); Show("original asked by the player", a);
            x.Game(a, "New game 7", ia);
            x.Game(a, "Not translated yet", ia); Show("not translated yet", a);
            x.Game(a, "\\u05E8\\u05DE\\u05D4 3", ia); Show("from the game's own tables", a);
            x.Game(a, "OK", ia); Show("same in both languages", a);
            x.Game(a, "Start", ia); Show("hindi", a);
            x.Game(b, ((TMPro.TMP_Text)a).text, ib); Show("hindi copied", b);
            x.Game(old, "New game 7", io); Show("old component", old);
            ((UnityEngine.UI.Text)old).horizontalOverflow = UnityEngine.UI.Wrap.Overflow;
            x.Game(old, "Start", io); x.Game(old, "New game 7", io); Show("old component, one line", old);
            w.WriteLine("asked|" + string.Join(",", x.Asked.ToArray()));
            object english = new TMPro.TextMeshProUGUI();
            x.Cache["Exit"] = "Esci";
            x.Game(english, "Exit", new TextTranslationInfo()); Show("left to right", english);
            w.WriteLine("kerning|" + kerning);
            w.Flush();
        }
    }
}
"""


def test_plugin(base):
    """The plugin compiled by PatchSmith in a fake game of each kind, with stand-ins for BepInEx and Harmony."""
    results = {}
    for kind in ("mono", "il2cpp"):
        game = os.path.join(base, "plugin-" + kind)
        core, managed = os.path.join(game, "BepInEx", "core"), os.path.join(game, "Game_Data", "Managed")
        dotnet = os.path.join(game, "dotnet")
        for folder in (core, managed, dotnet):
            os.makedirs(folder)
        empty = write(os.path.join(base, "Empty.cs"), "")
        ready = compile_cs(os.path.join(core, "0Harmony.dll"), [write(os.path.join(base, "Harmony.cs"), HARMONY)],
                           "-target:library")
        source = write(os.path.join(base, "BepInEx.cs"), BEPINEX)
        # (the real .NET takes the place of the one of the game)
        if kind == "mono":
            for name in ("mscorlib.dll", "System.dll"):
                shutil.copy(os.path.join(FRAMEWORK, name), managed)
            ready &= compile_cs(os.path.join(core, "BepInEx.dll"), [source], "-target:library")
        else:
            shutil.copy(os.path.join(FRAMEWORK, "mscorlib.dll"), os.path.join(dotnet, "System.Private.CoreLib.dll"))
            ready &= compile_cs(os.path.join(core, "BepInEx.Unity.IL2CPP.dll"), [source], "-target:library")
            for rel in adapter_unity._IL2CPP_REFERENCES:
                path = os.path.join(game, *rel.split("/"))
                if not os.path.exists(path):
                    ready &= compile_cs(path, [empty], "-target:library")
        info = {"backend": kind, "data_folder": os.path.join(game, "Game_Data")}
        try:
            adapter_unity._compile_writing(game, info)
        except adapter_unity.UnityError as e:
            print(e)
            ready = False
        plugin = os.path.join(game, *adapter_unity.WRITING_PLUGIN.split("/"))
        run = os.path.join(base, "run-" + kind)
        os.makedirs(run)
        names = [plugin] + [os.path.join(core, n) for n in os.listdir(core)]
        ready = ready and compile_cs(os.path.join(run, "game.exe"), [write(os.path.join(base, "Game.cs"), GAME)],
                                     *["-r:" + n for n in names])
        for n in names if ready else ():
            shutil.copy(n, run)
            if n == plugin:  # (compiled as .dll.tmp and then renamed: for .NET its name ends in .dll)
                shutil.copy(n, os.path.join(run, os.path.basename(n) + ".dll"))
        r = subprocess.run([os.path.join(run, "game.exe")], capture_output=True) if ready else None
        if r is not None and r.stderr:
            print(r.stderr.decode("utf-8", "replace"))
        results[kind] = r.stdout.decode("utf-8").splitlines() if r is not None else []
    lines = results["mono"]
    said = {x.split("|")[0]: x.split("|")[1:] for x in lines}
    check("the plugin compiles for Unity Mono and for IL2CPP, starts and does the same in both",
          lines and lines == results["il2cpp"] and lines[0] == "info: " + adapter_unity.WRITING_READY_WORDS)
    if not lines:
        return
    check("TextMesh Pro: the component draws from right to left, the number is turned; shown or copied again it "
          "stays so (%s)" % said["translated"],
          said["translated"] == ["משחק חדש 21", "True"] == said["shown again"] == said["copied by the game"])
    # (seen in Megabonk: the font's kerning also moves the letter, by a value that TextMesh Pro does not scale)
    check("TextMesh Pro: kerning is off in the components that have shown a text from right to left, and only there "
          "(%s)" % said["kerning"][0],
          said["left to right"] == ["Esci", "False"] and said["kerning"] == ["0" * 9 + "1"])
    check("TextMesh Pro: a text in another alphabet goes back to left to right (original, not translated yet, OK)",
          said["original asked by the player"] == ["New game 7", "False"]
          and said["not translated yet"] == ["Not translated yet", "False"]
          and said["same in both languages"] == ["OK", "False"])
    check("a text already translated in the game's own tables is prepared, without asking for its translation",
          said["from the game's own tables"] == ["רמה 3", "True"] and said["asked"] == ["Not translated yet"])
    check("Hindi: the i is moved once, also when the game copies the text",
          said["hindi"] == ["\u093f\u0915", "False"] == said["hindi copied"])
    check("old Text component: in the order in which it is drawn, divided in lines when it goes to a new line",
          said["old component"] == ["שדח קחשמ/12", "False"] and said["old component, one line"][0] == "12 שדח קחשמ")


# --- in the game ------------------------------------------------------------------------------------------------

def _fake_writing(folder, info):
    dest = os.path.join(folder, *adapter_unity.WRITING_PLUGIN.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    open(dest, "wb").write(b"MZ fake plugin")


def test_install(base):
    game = os.path.join(base, "install-game")
    test_unity.create_game(game)
    before = test_unity.fingerprints(game)
    plugin = os.path.join(game, *adapter_unity.WRITING_PLUGIN.split("/"))
    found = []
    for a in ("it", "ar", "he", "hi", "it"):
        adapter_unity.install(game, "en", a, "writing-game", silent)
        found.append(os.path.exists(plugin))
    check("the plugin is in the game only for Arabic, Hebrew and Hindi", found == [False, True, True, True, False])
    adapter_unity.install(game, "en", "ar", "writing-game", silent)
    adapter_unity.uninstall(game, "writing-game", silent)
    check("restored: the plugin goes away with the rest, folder as before", test_unity.fingerprints(game) == before)

    def broken(folder, info):
        raise adapter_unity.UnityError("no compiler")
    real, adapter_unity._compile_writing, lines = adapter_unity._compile_writing, broken, []
    try:
        adapter_unity.install(game, "en", "he", "writing-game", lines.append)
    finally:
        adapter_unity._compile_writing = real
    check("the plugin cannot be compiled: the rest is installed and it is said how the texts will look",
          adapter_unity.manifest_present(game) and any("backwards" in x and "no compiler" in x for x in lines))
    adapter_unity.uninstall(game, "writing-game", silent)


ARABIC = {"New game": "لعبة جديدة", "Welcome to the old mine": "مرحبا بك في المنجم القديم"}


def test_tables(base):
    """Games that PatchSmith translates in their own tables, without mods: for these languages BepInEx is needed."""
    automatic.PROFILES_FOLDER = os.path.join(base, "profiles")
    os.makedirs(automatic.PROFILES_FOLDER)

    class Arabic(backend.Fake):
        def translate_lines(self, lines, origin, dest_lang):
            return [ARABIC.get(r, "[%s] %s" % (dest_lang, r)) if dest_lang == "ar" else "[%s] %s" % (dest_lang, r)
                    for r in lines]
    real, automatic.create_backend = automatic.create_backend, lambda name, log=print: Arabic()

    def translate(game, a):
        lines = []
        profile, _full, d = automatic.analyze_and_translate(game, "en", a, backend="mymemory", log=lines.append)
        r = d["outcome"]
        return (r.code, r.engine, adapter_unity.manifest_present(game), os.path.exists(os.path.join(
            game, *adapter_unity.WRITING_PLUGIN.split("/")))), r, lines
    try:
        own = os.path.join(base, "own-tables")
        test_unity.create_il2cpp_game(own)
        path = os.path.join(own, "Game_Data", "resources.assets")
        table = json.dumps([{"key": "k%d" % k, "en": "The wolf guards %d gates" % k, "de": "Der Wolf %d" % k}
                            for k in range(320)])
        with open(path, "wb") as f:
            f.write(fake.serialized_file([fake.text_asset("Texts", table)], trees=False))
        loc = os.path.join(base, "loc-tables")
        bundle_folder = fake.il2cpp_game(loc, {
            "localization-string-tables-%s_assets_all.bundle" % name: fake.table_bundles(
                [("UI_" + code, code, list(texts))])
            for name, code, texts in (("english", "en", ("New game", "Welcome to the old mine")),
                                      ("german", "de", ("Neues Spiel", "Willkommen in der alten Mine")))},
            # (the only font of the game has no Arabic letters: Windows' one, given to XUnity, draws them)
            extra={"Game_Data/resources.assets": fake.font_file([("Texts SDF", string.printable, 0)], trees=False)})
        metadata = os.path.join(loc, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat")
        with open(metadata, "wb") as f:
            f.write(b"\xaf\x1b\xb1\xfa" + b"\x1f\x00\x00\x00" + b"\x00" * 64)
        for name, game, files in (("tables of its own", own, os.path.dirname(path)),
                                  ("Unity Localization", loc, bundle_folder)):
            before = test_unity.fingerprints(game)
            first, r, _ = translate(game, "ar")
            changed = test_unity.fingerprints(files) != {
                os.path.relpath(os.path.join(game, k), files): v for k, v in before.items()
                if os.path.join(game, k).startswith(files)}
            check("%s, Arabic: the tables are translated and BepInEx is installed with the plugin (%s)" % (name, first),
                  first == ("OK", "unity", True, True) and changed and "writing" not in r.extra)
            if game == loc:
                with open(os.path.join(files, "localization-string-tables-english_assets_all.bundle"), "rb") as f:
                    texts = [t for _, t in adapter_unity.adapter_unity_loc.TablesFile(f.read()).texts()]
                check("the tables have the Arabic as it is read, also with letters that the game's fonts lack (%s)"
                      % texts, texts == list(ARABIC.values()))
            then, _, _ = translate(game, "it")
            check("%s, then Italian: only the tables, the mod goes away (%s)" % (name, then),
                  then == ("OK", "unity-localization", False, False))
            automatic.restore(game, silent)
            check("%s: restored, folder as before" % name, test_unity.fingerprints(game) == before)
        entry = components.CATALOG["bepinex6_il2cpp_x64"]
        entry["metadata"] = (99, 106)
        try:
            found, r, lines = translate(loc, "he")
        finally:
            entry.pop("metadata")
        text = outcome.window(r)["text"]
        check("BepInEx cannot start in the game: only the tables, and it is said before and at the end (%s)" % (found,),
              found == ("OK", "unity-localization", False, False) and "backwards" in text
              and any("backwards" in x for x in lines[:-3]))
    finally:
        automatic.create_backend = real


def test_check(base):
    """After playing: the plugin is missing (game translated by an earlier version), or it did not start."""
    game = os.path.join(base, "check-game")
    test_unity.create_game(game)
    path = os.path.join(automatic.profiles_folder(), "writing-check.json")
    scan.save_json(path, {"name": "writing-check", "game_folder": game.replace(os.sep, "/"), "engine": "unity",
                          "source_language": "en", "target_language": "ar", "backend": "google", "live": "service",
                          "file": []})
    adapter_unity.install(game, "en", "ar", "writing-check", silent, local=path)
    plugin = os.path.join(game, *adapter_unity.WRITING_PLUGIN.split("/"))
    log_file = os.path.join(game, *adapter_unity.BEPINEX_LOG.split("/"))

    def found(log_text):
        write(log_file, log_text)
        later = time.time() + 60
        os.utime(log_file, (later, later))
        return [p for p in checks.check(path, apply=False, log=silent) if p.code == "WRITING"]
    started = "[Message:   BepInEx] Chainloader startup complete\n"
    ready = "[Info   :Patchsmith writing] " + adapter_unity.WRITING_READY_WORDS + "\n"
    good, bad = found(ready + started), found(started)
    os.remove(plugin)
    missing = found(ready + started)
    check("after playing: nothing to say if the plugin started; if it didn't, or if it is missing, it is said",
          not good and [p.safe for p in bad] == [False] and [p.safe for p in missing] == [True])
    checks.check(path, apply=True, log=silent)
    check("after playing: the missing plugin is put back", os.path.exists(plugin))


def main(base):
    os.makedirs(base, exist_ok=True)
    if adapter_unity._csc():
        test_texts(base)
        test_plugin(base)
    else:
        check("the C# compiler of Windows is there", False)
    test_unity.prepare_components(os.path.join(base, "components"))
    real = adapter_unity._compile_plugin, adapter_unity._compile_writing
    adapter_unity._compile_plugin, adapter_unity._compile_writing = test_unity._fake_plugin, _fake_writing
    try:
        test_install(base)
        test_tables(base)
        test_check(base)
    finally:
        adapter_unity._compile_plugin, adapter_unity._compile_writing = real
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
