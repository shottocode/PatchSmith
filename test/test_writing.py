"""Tests of the languages that Unity cannot write by itself (Arabic, Hebrew, Hindi), without games or downloads:
- PatchsmithShaping.cs: the forms of the Arabic letters, the order, the tags, the new lines, the Hindi i;
- PatchsmithWriting.cs inside a small copy of XUnity's logic, with fake text components (TextMesh Pro, the old Text);
  both are compiled with Windows' csc, as PatchSmith does in the games;
- PatchsmithTyping.cs in the same copy, with games that write their dialogues one letter at a time;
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

from patchsmith import adapter_unity, adapter_unity_loc, checks, components, outcome, scan  # noqa: E402
from patchsmith import auto as automatic, backend  # noqa: E402
from patchsmith.text import DETAIL  # noqa: E402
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
    public struct Vector4 { public float x, y, z, w; }
    public struct Rect { public float width { get; set; } public float height { get; set; } }
    public class RectTransform { public Rect rect { get; set; } }
}
namespace UnityEngine.UI
{
    public enum Wrap { Wrap, Overflow }
    public class Settings { }
    public class Generator { public float GetPreferredWidth(string s, Settings how) { return s.Length * 2; } }
    public class Graphic
    {
        public Graphic() { rectTransform = new RectTransform(); Space(10, 10); }
        public RectTransform rectTransform { get; private set; }
        public void Space(float width, float height)
        {
            Rect r = new Rect(); r.width = width; r.height = height; rectTransform.rect = r;
        }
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
    public enum Overflowing { Overflow, Ellipsis, Masking, Truncate, ScrollRect }
    public class TMP_Text : UnityEngine.UI.Graphic
    {
        public TMP_Text() { enableKerning = true; fontSize = 40; fontSizeMin = 18; fontSizeMax = 72; }
        public bool enableAutoSizing { get; set; }
        public bool enableWordWrapping { get; set; }
        public float fontSize { get; set; }
        public float fontSizeMin { get; set; }
        public float fontSizeMax { get; set; }
        public UnityEngine.Vector4 margin { get; set; }
        public Overflowing overflowMode { get; set; }
        public static int Measured;
        // (every letter is half as wide as it is high)
        public UnityEngine.Vector2 GetPreferredValues(string text, float width, float height)
        {
            Measured++;
            UnityEngine.Vector2 v = new UnityEngine.Vector2();
            float size = enableAutoSizing ? fontSizeMax : fontSize;
            v.x = text.Length * size / 2;
            v.y = size * (enableWordWrapping ? (float)Math.Ceiling(v.x / width) : 1);
            return v;
        }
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
        public List<float> Waits = new List<float>();  // (seconds, for each text of Asked)

        object Run(string name, object result, params object[] all)  // {name, value, name, value...}
        {
            MethodInfo prefix;
            if (!Harmony.Prefixes.TryGetValue(name, out prefix)) return true;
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
            if (_isInTranslatedMode) SetText(ui, info.TranslatedText, true, originalText, info);
        }
        private bool _isInTranslatedMode = true;
        public void Translations(bool shown) { _isInTranslatedMode = shown; }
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
            else
            {
                Asked.Add(text);
                WaitForTextStablization(ui, info, 0.1f, 60, 0, null, null);
            }
            return found;
        }
        private System.Collections.IEnumerator WaitForTextStablization(object ui, TextTranslationInfo info, float delay,
            int maxTries, int currentTries, Action<string> onTextStabilized, Action onMaxTriesExceeded)
        {
            object[] a = { "ui", ui, "info", info, "delay", delay };
            Run("WaitForTextStablization", null, a);
            Waits.Add((float)a[5]);
            return null;
        }
        public void Game(object ui, string text, TextTranslationInfo info)
        {
            if (text != null) ui.GetType().GetProperty("text").SetValue(ui, text, null);
            TranslateOrQueueWebJob(ui, null, true, info);
        }
        public void Update() { Run("Update", null); }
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
        static TMPro.TextMeshProUGUI Box(float width, float height, bool lines)
        {
            TMPro.TextMeshProUGUI t = new TMPro.TextMeshProUGUI();
            t.Space(width, height);
            t.enableWordWrapping = lines;
            return t;
        }
        static void Size(string what, TMPro.TMP_Text t)
        {
            w.WriteLine(what + "|" + t.text + "|" + t.enableAutoSizing + "|" + t.fontSize + "|" + t.fontSizeMax + "|"
                + t.fontSizeMin);
        }
        static void Spaces(AutoTranslationPlugin x)
        {
            x.Cache["Options"] = "Impostazioni"; x.Cache["Exit"] = "Esci";
            x.Cache["A long sentence"] = "Una frase che diventa molto piu' lunga";
            x.Cache["Two short lines"] = "Due righe corte";
            TextTranslationInfo i = new TextTranslationInfo();
            TMPro.TextMeshProUGUI button = Box(200, 50, false);
            x.Game(button, "Options", i); x.Update(); Size("too long", button);
            x.Game(button, null, i); x.Update(); Size("too long, shown again", button);
            button.fontSize = 33;  // (the size that TextMesh Pro has chosen)
            x.Game(button, "Exit", i); x.Update(); Size("then a short one", button);
            TMPro.TextMeshProUGUI tiny = Box(20, 10, false);
            x.Game(tiny, "Options", new TextTranslationInfo()); x.Update(); Size("not its real space", tiny);
            TMPro.TextMeshProUGUI own = Box(200, 50, false);
            own.enableAutoSizing = true;
            x.Game(own, "Options", new TextTranslationInfo()); x.Update(); Size("resized by the game", own);
            own = Box(200, 50, false);
            own.enableAutoSizing = true; own.fontSizeMin = 30; own.fontSizeMax = 40;
            x.Cache["Go"] = "Una frase lunga"; i = new TextTranslationInfo();
            x.Game(own, "Go", i); x.Update(); Size("resized by the game, not enough", own);
            x.Game(own, "Exit", i); x.Update(); Size("resized by the game, then a short one", own);
            TMPro.TextMeshProUGUI late = Box(0, 0, false), other = Box(0, 0, false), never = Box(0, 0, false);
            i = new TextTranslationInfo();
            x.Game(late, "Options", new TextTranslationInfo()); x.Game(other, "Options", i);
            x.Game(never, "Options", new TextTranslationInfo()); Size("without a size", late);
            x.Update(); late.Space(200, 50); other.Space(200, 50); x.Game(other, "Exit", i);
            x.Update(); Size("with a size one frame later", late); Size("with another text by then", other);
            for (int n = 0; n < 200; n++) x.Update();
            never.Space(200, 50); x.Update(); Size("without a size for too long", never);
            TMPro.TextMeshProUGUI lines = Box(200, 90, true);
            x.Game(lines, "Two short lines", new TextTranslationInfo()); x.Update(); Size("lines, inside", lines);
            lines = Box(200, 90, true);
            x.Game(lines, "A long sentence", new TextTranslationInfo()); x.Update(); Size("lines, too many", lines);
            lines = Box(200, 90, true);
            x.Cache["Set"] = "<b>Impostazioni</b>";
            x.Cache["Play"] = "\\u3042\\u3044\\u3046\\u3048"
                + "\\u304A\\u304B\\u304D\\u304F\\u3051\\u3053\\u3055\\u3057";
            x.Game(lines, "Set", new TextTranslationInfo()); x.Update(); Size("lines, a word cut in two", lines);
            lines = Box(200, 90, true);
            x.Game(lines, "Play", new TextTranslationInfo()); x.Update(); Size("lines, japanese", lines);
            lines = Box(200, 90, true);
            lines.overflowMode = TMPro.Overflowing.ScrollRect;
            x.Game(lines, "A long sentence", new TextTranslationInfo()); x.Update(); Size("lines, scrolling", lines);
            UnityEngine.Vector4 sides = new UnityEngine.Vector4(); sides.x = 20; sides.z = 30;
            TMPro.TextMeshProUGUI margins = Box(260, 50, false);
            margins.margin = sides;
            x.Game(margins, "Options", new TextTranslationInfo()); x.Update(); Size("margins", margins);
            Changes(x);
        }
        // What the game does by itself, before or after the text.
        static void Changes(AutoTranslationPlugin x)
        {
            TextTranslationInfo i = new TextTranslationInfo();
            TMPro.TextMeshProUGUI t = Box(200, 50, false);
            x.Game(t, "Options", i); Size("in the same frame", t);
            t.Space(400, 50); x.Update(); Size("its box grows with the text", t);
            t = Box(200, 50, false); i = new TextTranslationInfo();
            x.Game(t, "Options", i); t.fontSize = 20; x.Update(); Size("the size after the text", t);
            t = Box(200, 50, false); i = new TextTranslationInfo();
            x.Game(t, "Options", i); x.Update();
            t.fontSize = 20; x.Game(t, "Exit", i); x.Update(); Size("another size", t);
            t.fontSize = 40; x.Game(t, "Options", i); x.Update();
            t.enableAutoSizing = false; t.fontSize = 30; x.Game(t, "Exit", i); x.Update();
            Size("no more resizing", t);
            t.fontSize = 40; x.Game(t, "Options", i); x.Update();
            x.Cache["Options 2"] = "Impostazioni 2";
            x.Game(t, "Options 2", i); Size("already smaller, at once", t);
            x.Game(t, "250", i); x.Update(); Size("then a number", t);
            t = Box(200, 50, false); i = new TextTranslationInfo();
            x.Translations(false); TMPro.TMP_Text.Measured = 0;
            x.Game(t, "Options", i); x.Update(); w.WriteLine("originals shown|" + TMPro.TMP_Text.Measured);
            x.Translations(true); x.Update(); Size("translations again", t);
        }
        // The texts that XUnity would ask for at once, of those that a game gives to a component one after the other.
        static void Soon(AutoTranslationPlugin x, string what, object t, TextTranslationInfo i, int pause,
            params string[] texts)
        {
            int asked = x.Asked.Count;
            foreach (string s in texts)
            {
                x.Game(t, s, i);
                System.Threading.Thread.Sleep(pause);
            }
            string soon = "";
            for (int n = asked; n < x.Asked.Count; n++) if (x.Waits[n] < 0.5f) soon += "|" + x.Asked[n];
            w.WriteLine(what + soon);
        }
        static string[] Letters(string text, string hidden)
        {
            string[] all = new string[text.Length];
            for (int n = 1; n <= text.Length; n++)
                all[n - 1] = text.Substring(0, n) + (hidden == null ? "" : hidden + text.Substring(n) + "</color>");
            return all;
        }
        static void Typing(AutoTranslationPlugin x)
        {
            TextTranslationInfo i = new TextTranslationInfo();
            TMPro.TextMeshProUGUI t = Box(900, 90, false);
            Soon(x, "the first one", t, i, 0, Letters("Alas! Our mana reserves have been depleted.", null));
            Soon(x, "the next one", t, i, 0, Letters("We have to go back.", null));
            Soon(x, "another component", Box(900, 90, false), new TextTranslationInfo(), 0,
                Letters("Who is it?", null));
            Soon(x, "by words", t, i, 0, "The", "The old", "The old king", "The old king sleeps.");
            foreach (string hidden in new string[] { "<color=#00000000>", "<#FFF0>", "<alpha=#00>" })
                Soon(x, "invisible letters " + hidden, Box(900, 90, false), new TextTranslationInfo(), 0,
                    Letters("Go away!", hidden));
            Soon(x, "a color", Box(900, 90, false), new TextTranslationInfo(), 0, "Take <color=#FF0000>care</color>!");
            Soon(x, "a counter", Box(900, 90, false), new TextTranslationInfo(), 0, "Gold: 97", "Gold: 98", "Gold: 99",
                "Gold: 100", "Gold: 101");
            Soon(x, "dots", Box(900, 90, false), new TextTranslationInfo(), 0, "Loading", "Loading.", "Loading..",
                "Loading...");
            Soon(x, "a menu", Box(900, 90, false), new TextTranslationInfo(), 0, "Inventory");
            Soon(x, "slowly", t, i, 950, "A sword.", "A shield.", "A long rope.", "A lamp.", "A map.");
            x.Cache["The dragon"] = "Il drago"; x.Cache["The dragon sleeps."] = "Il drago dorme.";
            string shown = "";
            foreach (string s in Letters("The dragon sleeps.", null)) { x.Game(t, s, i); shown += "|" + t.text; }
            w.WriteLine("on the screen" + shown);
        }
        static void Main(string[] args)
        {
            w = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
            Console.SetOut(w);
            object mine = Activator.CreateInstance(typeof(PatchsmithWriting));
            MethodInfo start = mine.GetType().GetMethod("Awake", BindingFlags.Instance | BindingFlags.NonPublic)
                ?? mine.GetType().GetMethod("Load");
            start.Invoke(mine, null);
            AutoTranslationPlugin x = new AutoTranslationPlugin();
            if (args.Length > 0)
            {
                if (args[0] == "typing") Typing(x);
                else Spaces(x);
                w.Flush();
                return;
            }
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
    results, spaces, typing = {}, {}, {}
    for kind, a in (("mono", "ar"), ("il2cpp", "ar"), ("mono", "it")):
        game = os.path.join(base, "plugin-%s-%s" % (kind, a))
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
            adapter_unity._compile_writing(game, info, a)
        except adapter_unity.UnityError as e:
            print(e)
            ready = False
        plugin = os.path.join(game, *adapter_unity.WRITING_PLUGIN.split("/"))
        run = os.path.join(base, "run-%s-%s" % (kind, a))
        os.makedirs(run)
        names = [plugin] + [os.path.join(core, n) for n in os.listdir(core)]
        ready = ready and compile_cs(os.path.join(run, "game.exe"), [write(os.path.join(base, "Game.cs"), GAME)],
                                     *["-r:" + n for n in names])
        for n in names if ready else ():
            shutil.copy(n, run)
            if n == plugin:  # (compiled as .dll.tmp and then renamed: for .NET its name ends in .dll)
                shutil.copy(n, os.path.join(run, os.path.basename(n) + ".dll"))
        started = [(where, subprocess.Popen([os.path.join(run, "game.exe")] + arguments, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE))
                   for where, arguments in ((results, []), (spaces, ["spaces"]), (typing, ["typing"])) if ready]
        for where, r in started:
            out, errors = r.communicate()
            if errors:
                print(errors.decode("utf-8", "replace"))
            where[kind, a] = out.decode("utf-8").splitlines()
        for where in (results, spaces, typing):
            where.setdefault((kind, a), [])
    lines = results["mono", "ar"]
    said = {x.split("|")[0]: x.split("|")[1:] for x in lines}
    check("the plugin compiles for Unity Mono and for IL2CPP, starts and does the same in both",
          lines and lines == results["il2cpp", "ar"] and lines[0] == "info: " + adapter_unity.WRITING_READY_WORDS)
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


    # --- the translations too long for their space, in every language
    lines = spaces["mono", "it"]
    said = {x.split("|")[0]: x.split("|")[1:] for x in lines}
    check("other languages: the plugin starts, and leaves the letters and the direction as they are",
          results["mono", "it"][1:2] == ["translated|משחק חדש 12|False"] and lines[1:]
          and lines == spaces["mono", "ar"] == spaces["il2cpp", "ar"])
    check("a translation too long for its space becomes smaller, down to 60% (one line, several lines, a word "
          "longer than the line, margins)",
          said["too long"] == ["Impostazioni", "True", "40", "40", "24"] == said["too long, shown again"]
          == said["margins"] and said["lines, too many"][1:] == ["True", "40", "40", "24"]
          == said["lines, a word cut in two"][1:])
    check("the next text of the same component, if it is short, goes back to the size chosen by the game",
          said["then a short one"] == ["Esci", "False", "40", "72", "18"]
          and said["resized by the game, then a short one"][1:] == ["True", "40", "40", "30"])
    check("a text that the game resizes by itself, but not enough for the translation: only its limit becomes lower",
          said["resized by the game, not enough"][1:] == ["True", "40", "40", "24"])
    check("components without a size when they get the text: looked at again in the next frames, if the text is still "
          "that one", said["without a size"][1:] == ["False", "40", "72", "18"] == said["with another text by then"][1:]
          == said["without a size for too long"][1:]
          and said["with a size one frame later"][1:] == ["True", "40", "40", "24"])
    as_made = ["False", "40", "72", "18"]
    check("measured one frame later: a box that grows with the text, or a size chosen after the text, count",
          said["in the same frame"][1:] == as_made == said["its box grows with the text"][1:]
          and said["the size after the text"][1:] == ["False", "20", "72", "18"])
    check("a size that the game chooses later stays: another one, or with the resizing turned off (%s, %s)"
          % (said["another size"], said["no more resizing"]),
          said["another size"] == ["Esci", "False", "20", "72", "18"]
          and said["no more resizing"] == ["Esci", "False", "30", "72", "18"])
    check("a component already smaller: another long text at once, without a frame at the full size; a text without a "
          "translation goes back to the size chosen by the game",
          said["already smaller, at once"] == ["Impostazioni 2", "True", "40", "40", "24"]
          and said["then a number"] == ["250"] + as_made)
    check("while XUnity shows the original texts nothing is measured, and it is done when the translations are back",
          said["originals shown"] == ["0"] and said["translations again"][1:] == ["True", "40", "40", "24"])
    check("left as they are: a space where the original was not inside, a text the game resizes by itself, "
          "translations that are inside, texts that scroll",
          said["not its real space"][1:] == ["False", "40", "72", "18"] == said["lines, inside"][1:]
          == said["lines, japanese"][1:]
          == said["lines, scrolling"][1:] and said["resized by the game"][1:] == ["True", "40", "72", "18"])
    check_typing(typing)


def check_typing(typing):
    """The texts that change many times in a moment, like the dialogues written letter by letter (PatchsmithTyping.cs):
    which ones XUnity would ask for after a tenth of a second (the others wait as long as it does by itself)."""
    lines = typing["mono", "it"]
    for x in lines[1:]:
        print("      " + x)
    said = {x.split("|")[0]: x.split("|")[1:] for x in lines}
    check("letter by letter: the same with Unity Mono, IL2CPP and in the languages written from right to left",
          len(lines) == 14 and lines == typing["mono", "ar"] == typing["il2cpp", "ar"])
    if len(lines) != 14:
        return
    # (until the third text of a component it is not known that it changes this way)
    check("a dialogue written letter by letter: only the first two letters of the first one are asked for at once",
          said["the first one"] == ["A", "Al"] and not said["the next one"] and not said["another component"]
          and not said["by words"])
    check("...also when the letters to come are there, in a color that can't be seen", not any(
        said["invisible letters " + h] for h in ("<color=#00000000>", "<#FFF0>", "<alpha=#00>"))
          and said["a color"] == ["Take <color=#FF0000>care</color>!"])
    check("a counter that runs: two values, not all of them", said["a counter"] == ["Gold: 97", "Gold: 98"])
    check("the other new texts are asked for at once, as before", said["a menu"] == ["Inventory"]
          and said["dots"] == ["Loading", "Loading.", "Loading..", "Loading..."])
    check("a component that has written letter by letter, and no longer does, goes back to the short wait",
          said["slowly"] == ["A lamp.", "A map."])
    check("what is on the screen is left to XUnity", said["on the screen"] == [
        {"The dragon": "Il drago", "The dragon sleeps.": "Il drago dorme."}.get(t, t)
        for t in ("The dragon sleeps."[:n] for n in range(1, 19))])


# --- in the game ------------------------------------------------------------------------------------------------

def _fake_writing(folder, info, a):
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
    check("the plugin is in the game for every language", found == [True] * 5)
    adapter_unity.install(game, "en", "ar", "writing-game", silent)
    adapter_unity.uninstall(game, "writing-game", silent)
    check("restored: the plugin goes away with the rest, folder as before", test_unity.fingerprints(game) == before)

    def broken(folder, info, a):
        raise adapter_unity.UnityError("no compiler")
    real, adapter_unity._compile_writing, lines = adapter_unity._compile_writing, broken, []
    try:
        adapter_unity.install(game, "en", "he", "writing-game", lines.append)
    finally:
        adapter_unity._compile_writing = real
    check("the plugin cannot be compiled: the rest is installed and it is said how the texts will look",
          adapter_unity.manifest_present(game) and any("backwards" in x and "no compiler" in x for x in lines)
          and not os.path.exists(plugin))
    adapter_unity._compile_writing, lines = broken, []
    try:
        adapter_unity.install(game, "en", "it", "writing-game", lines.append)
    finally:
        adapter_unity._compile_writing = real
    said = [x for x in lines if "no compiler" in x]
    check("the same for the other languages: only a line in the details of the log (%s)" % said,
          len(said) == 1 and said[0].startswith(DETAIL) and "become smaller" in said[0])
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
                [("UI_" + code, code, [*texts, *(guards % k for k in range(320))])])  # (the texts of the whole game)
            for name, code, guards, texts in (
                ("english", "en", "The wolf guards %d gates", ("New game", "Welcome to the old mine")),
                ("german", "de", "Der Wolf bewacht %d Tore", ("Neues Spiel", "Willkommen in der alten Mine")))},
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
                    texts = [t for _, t in adapter_unity_loc.TablesFile(f.read()).texts()]
                check("the tables have the Arabic as it is read, also with letters that the game's fonts lack (%s)"
                      % texts[:2], texts[:2] == list(ARABIC.values()))
            installed = test_unity.fingerprints(game), test_unity.fingerprints(automatic.PROFILES_FOLDER)
            tried = automatic.try_phrases(game, "en", "it", "mymemory", silent)
            check("%s, 'Try 20 phrases' in Italian: the mod stays, and nothing changes" % name,
                  isinstance(tried, dict) and tried["pairs"] and tried["texts"] > 300 and installed == (
                      test_unity.fingerprints(game), test_unity.fingerprints(automatic.PROFILES_FOLDER)))
            then, _, _ = translate(game, "it")
            check("%s, then Italian: only the tables, the mod goes away (%s)" % (name, then),
                  then == ("OK", "unity-localization", False, False))
            automatic.restore(game, silent)
            check("%s: restored, folder as before" % name, test_unity.fingerprints(game) == before)
        found, r, lines = translate(loc, "ru")
        check("Russian, whose letters the game's font lacks: BepInEx is installed, for a font of Windows (%s)"
              % (found,), found == ("OK", "unity", True, True) and any("with a font of Windows" in x for x in lines))
        found, _, _ = translate(loc, "pl")
        check("then Polish, whose letters can be replaced: only the tables (%s)" % (found,),
              found == ("OK", "unity-localization", False, False))
        automatic.restore(loc, silent)
        before, saved = test_unity.fingerprints(loc), open(automatic.find_profile(loc), encoding="utf-8").read()
        with open(os.path.join(own, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), "wb") as f:
            f.write(b"\xaf\x1b\xb1\xfa" + b"\x1f\x00\x00\x00" + b"\x00" * 64)
        entry = components.CATALOG["bepinex6_il2cpp_x64"]
        entry["metadata"] = (99, 106)
        try:
            found, r, lines = translate(own, "he")
            refused = translate(loc, "ru")[1]
            with open(os.path.join(own, "Game_Data", "sharedassets0.assets"), "wb") as f:
                f.write(fake.font_file([("Texts SDF", string.printable, 0)], trees=False))
            refused_own = translate(own, "ru")[1]
        finally:
            entry.pop("metadata")
        text = outcome.window(r)["text"]
        check("BepInEx cannot start in the game: only the tables, and it is said before and at the end (%s)" % (found,),
              found == ("OK", "unity-localization", False, False) and "backwards" in text
              and any("backwards" in x for x in lines[:-3]))
        check("... and a language whose letters the game's font lacks is refused before translating (%s)" % refused,
              refused.code == refused_own.code == "NOT_SUPPORTED" and refused.reason == refused_own.reason
              and "don't have the letters of this language" in refused.reason
              and test_unity.fingerprints(loc) == before
              and open(automatic.find_profile(loc), encoding="utf-8").read() == saved)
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
