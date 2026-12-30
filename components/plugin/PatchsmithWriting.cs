// Patchsmith - the translations on the screen of the Unity games translated by XUnity.AutoTranslator (plugin for
// BepInEx 5, and for BepInEx 6 IL2CPP when compiled with -define:IL2CPP).
// All the translations pass through one method of XUnity, which gives them to the text component. There:
// - a translation too long for its space becomes smaller, if the original text was inside it (see Fit): XUnity does it
//   by itself only with the old UnityEngine.UI.Text, and most games use TextMesh Pro;
// - a dialogue written one letter at a time is asked for when it is whole, not at every letter (see
//   PatchsmithTyping.cs);
// - with -define:SHAPING (Arabic, Hebrew and Hindi) the text is written as it is read. Unity's components draw the
//   characters one by one, from left to right: the text is prepared (see PatchsmithShaping.cs) and, with TextMesh Pro,
//   the component is told to draw from right to left. The translations in XUnity's cache and in Patchsmith's memory
//   stay as they are read: only what goes on the screen changes.
// It writes one line to BepInEx's log, which Patchsmith reads after playing ("Patchsmith writing: ready").
// Compiled by Patchsmith with csc (C# 5) against the game's libraries. The text components are reached by name: the
// libraries of an IL2CPP game do not exist yet when Patchsmith compiles.
using System;
using System.Collections.Generic;
using System.Reflection;
using BepInEx;
using HarmonyLib;
#if IL2CPP
using BepInEx.Unity.IL2CPP;
#endif

[BepInPlugin("patchsmith.writing", "Patchsmith writing", "1.2.0")]
[BepInDependency("gravydevsupreme.xunity.autotranslator")]
#if IL2CPP
public class PatchsmithWriting : BasePlugin
{
    public override void Load()
    {
        Writing.Start(delegate(string m) { Log.LogInfo(m); }, delegate(string m) { Log.LogWarning(m); });
    }
}
#else
public class PatchsmithWriting : BaseUnityPlugin
{
    void Awake()
    {
        Writing.Start(delegate(string m) { Logger.LogInfo(m); }, delegate(string m) { Logger.LogWarning(m); });
    }
}
#endif

static partial class Writing
{
    const BindingFlags All = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    const int Remembered = 20000;

    static Action<string> warn;
    static int warnings;
    static bool canWait;
    static MethodInfo setTranslatedText;
    static PropertyInfo translatedText, originalText;
    // {prepared text: the text as it is read}: the game may copy what it finds in a component into another one
    static readonly Dictionary<string, string> made = new Dictionary<string, string>();
    // {text: prepared}, for each of the two ways of drawing (some components ask for it at every frame)
    static readonly Dictionary<string, string> forRight = new Dictionary<string, string>();
    static readonly Dictionary<string, string> forLeft = new Dictionary<string, string>();
    static readonly Dictionary<Type, Component> components = new Dictionary<Type, Component>();
    // {what XUnity knows of a component: its translation and size}, for the components made smaller by us
    static readonly Dictionary<object, Fitted> smaller = new Dictionary<object, Fitted>();
    // the same ones, and the translations to be measured: looked at in turn, some in each frame
    static readonly List<Fitted> watched = new List<Fitted>();
    static readonly List<Waiting> waiting = new List<Waiting>();
    static int nextWatched, nextWaiting;
    static FieldInfo translations;  // of XUnity: false while it shows the original texts (ALT+T)

    public static void Start(Action<string> info, Action<string> warning)
    {
        warn = warning;
        try
        {
            const string core = "XUnity.AutoTranslator.Plugin.Core.";
            Type plugin = Find(core + "AutoTranslationPlugin");
            Type state = Find(core + "TextTranslationInfo");
            if (plugin == null || state == null) throw new Exception("XUnity.AutoTranslator not found");
            translatedText = state.GetProperty("TranslatedText", All);
            originalText = state.GetProperty("OriginalText", All);
            setTranslatedText = Method(plugin, "SetTranslatedText", "ui", "translatedText", "originalText", "info");
#if SHAPING
            MethodInfo setText = Method(plugin, "SetText", "ui", "text", "isTranslated", "originalText", "info");
#endif
            MethodInfo changed = Method(plugin, "TranslateOrQueueWebJob", "ui", "text", "ignoreComponentState", "info");
            Harmony harmony = new Harmony("patchsmith.writing");
            harmony.Patch(setTranslatedText, Own("BeforeTranslation"));
            MethodInfo frame = plugin.GetMethod("Update", All, null, Type.EmptyTypes, null);
            canWait = frame != null;
            translations = plugin.GetField("_isInTranslatedMode", All);
            if (translations != null && translations.FieldType != typeof(bool)) translations = null;
            if (canWait) harmony.Patch(frame, Own("EachFrame"));
#if SHAPING
            harmony.Patch(setText, Own("BeforeText"));
#endif
            harmony.Patch(changed, Own("BeforeGameText"));
            try
            {
                StartTyping(plugin, harmony);
            }
            catch (Exception e)
            {
                warning("Patchsmith writing: the texts written one letter at a time are asked for at every letter ("
                    + e.Message + ")");
            }
            info("Patchsmith writing: ready");
        }
        catch (Exception e)
        {
            warn("Patchsmith writing: not ready (" + e.Message + ")");
        }
    }

    // (not AccessTools.TypeByName: it reads every type of the game, and fills BepInEx's log with those it can't load)
    static Type Find(string name)
    {
        foreach (Assembly a in AppDomain.CurrentDomain.GetAssemblies())
        {
            Type type = a.GetType(name, false);
            if (type != null) return type;
        }
        return null;
    }

    static MethodInfo Method(Type type, string name, params string[] parameters)
    {
        foreach (MethodInfo m in type.GetMethods(All | BindingFlags.DeclaredOnly))
        {
            ParameterInfo[] found = m.GetParameters();
            bool same = m.Name == name && found.Length == parameters.Length;
            for (int i = 0; same && i < found.Length; i++) same = found[i].Name == parameters[i];
            if (same) return m;
        }
        throw new Exception("this XUnity.AutoTranslator has no " + name);
    }

    static HarmonyMethod Own(string name)
    {
        return new HarmonyMethod(typeof(Writing).GetMethod(name, BindingFlags.Static | BindingFlags.NonPublic));
    }

    static void Problem(Exception e)
    {
        if (warnings++ < 3) warn("Patchsmith writing: " + e);
    }

    // --- XUnity's methods, before they run ---------------------------------------------------------------------

    // void SetTranslatedText(object ui, string translatedText, string originalText, TextTranslationInfo info)
    static void BeforeTranslation(object __instance, object ui, ref string translatedText, string originalText,
        object info)
    {
        try
        {
#if SHAPING
            translatedText = Prepare(ui, translatedText);
#endif
            if (originalText == null && info != null) originalText = (string)Writing.originalText.GetValue(info, null);
            if (info != null) Changed(__instance, ui, originalText, translatedText, info);
        }
        catch (Exception e)
        {
            Problem(e);
        }
    }

    // void SetText(object ui, string text, bool isTranslated, string originalText, TextTranslationInfo info)
    static void BeforeText(object ui, string text, bool isTranslated)
    {
        try
        {
            Component.Of(ui).Turn(ui, isTranslated && PatchsmithShaping.RightToLeft(text));
        }
        catch (Exception e)
        {
            Problem(e);
        }
    }

    // string TranslateOrQueueWebJob(object ui, string text, bool ignoreComponentState, TextTranslationInfo info): the
    // game has changed a text (text is null when it has to be read from the component).
    static bool BeforeGameText(object __instance, object ui, string text, object info, ref string __result)
    {
        try
        {
            Component component = Component.Of(ui);
            string now = text ?? component.Text(ui);
            if (string.IsNullOrEmpty(now)) return true;
            if (following && info != null) Follow(now, info);
#if SHAPING
            if (info != null && now == (string)translatedText.GetValue(info, null)) return true;  // put there by us
            if (!made.ContainsKey(now) && !PatchsmithShaping.NeedsWork(now))
            {
                // the original text comes back until its translation is ready
                if (!PatchsmithShaping.RightToLeft(now)) component.Turn(ui, false);
                return true;
            }
            if (!PatchsmithShaping.Mostly(now)) return true;
            // already in the language of the translation (from the game's tables, or copied from another component)
            setTranslatedText.Invoke(__instance, new object[] { ui, now, null, info });
            __result = null;
            return false;
#else
            return true;
#endif
        }
        catch (Exception e)
        {
            Problem(e);
            return true;
        }
    }

    // --- the text ------------------------------------------------------------------------------------------------

    static string Prepare(object ui, string text)
    {
        if (string.IsNullOrEmpty(text)) return text;
        string read;
        if (made.TryGetValue(text, out read)) text = read;
        else if (!PatchsmithShaping.NeedsWork(text)) return text;
        string ready = PatchsmithShaping.Hindi(text);
        if (PatchsmithShaping.RightToLeft(ready))
        {
            Component component = Component.Of(ui);
            float width = component.CanTurn ? 0 : component.Width(ui);
            Dictionary<string, string> known = component.CanTurn ? forRight : forLeft;
            if (width > 0)
                ready = PatchsmithShaping.ForLeftToRight(ready, component.Ruler(ui), width);
            else if (!known.TryGetValue(text, out ready))
            {
                ready = component.CanTurn ? PatchsmithShaping.ForRightToLeft(text)
                    : PatchsmithShaping.ForLeftToRight(text, null, 0);
                Remember(known, text, ready);
            }
        }
        if (ready != text) Remember(made, ready, text);
        return ready;
    }

    static void Remember(Dictionary<string, string> where, string key, string value)
    {
        if (where.Count >= Remembered) where.Clear();
        where[key] = value;
    }

    // --- a translation too long for its space ----------------------------------------------------------------------

    const float Smallest = 0.6f;  // (of the size chosen by the game: smaller than this it is hard to read)

    const int Frames = 120, MaxWaiting = 3000, EachTime = 200, WatchedEachTime = 20;

    // How the game made a component that we changed.
    class Fitted
    {
        public object Ui, Info;
        public string Text;
        public bool Auto;
        public float Size, Smallest, Largest;
    }

    class Waiting
    {
        public object Ui, Info;
        public string Original, Translated;
        public int Frames;
    }

    // Before XUnity's Update. While XUnity shows the original texts nothing is measured: a text measured is left in the
    // component's memory, and could be drawn in place of the original.
    static void EachFrame(object __instance)
    {
        if (!Translating(__instance)) return;
        for (int i = Math.Min(waiting.Count, EachTime); i > 0; i--)
        {
            if (nextWaiting >= waiting.Count) nextWaiting = 0;
            Waiting x = waiting[nextWaiting];
            bool done = true;
            try
            {
                if (Shows(x.Info, x.Translated))
                    done = Fit(x.Ui, x.Original, x.Translated, x.Info) || ++x.Frames > Frames;
            }
            catch (Exception)
            {
                // the game has destroyed the component
            }
            if (done) TakeOut(waiting, nextWaiting);
            else nextWaiting++;
        }
        for (int i = Math.Min(watched.Count, WatchedEachTime); i > 0; i--)
        {
            if (nextWatched >= watched.Count) nextWatched = 0;
            Fitted x = watched[nextWatched], now;
            bool ours = smaller.TryGetValue(x.Info, out now) && now == x;
            if (ours && Shows(x.Info, x.Text))
            {
                nextWatched++;
                continue;
            }
            TakeOut(watched, nextWatched);
            if (!ours) continue;
            // the game has put there a text without a translation (e.g. a number)
            smaller.Remove(x.Info);
            try
            {
                Component.Of(x.Ui).Put(x.Ui, x);
            }
            catch (Exception)
            {
                // the game has destroyed the component
            }
        }
    }

    static void TakeOut<T>(List<T> list, int at)
    {
        list[at] = list[list.Count - 1];
        list.RemoveAt(list.Count - 1);
    }

    static bool Translating(object plugin)
    {
        return translations == null || (bool)translations.GetValue(plugin);
    }

    static bool Shows(object info, string translated)
    {
        return (string)translatedText.GetValue(info, null) == translated;
    }

    // A component gets a translation. It is measured in the next frame: by then the game has chosen the size of the
    // letters, if it does so after the text, and has made its own box larger, if it follows the text. A component
    // already made smaller is measured at once, or a text that changes often would go back and forth between two sizes.
    static void Changed(object plugin, object ui, string original, string translated, object info)
    {
        if (string.IsNullOrEmpty(original)) original = Component.Of(ui).Text(ui);  // (the game's text is still there)
        bool now = !canWait || smaller.ContainsKey(info) && Translating(plugin);
        if (now && Fit(ui, original, translated, info) || !canWait || waiting.Count >= MaxWaiting) return;
        Waiting x = new Waiting();
        x.Ui = ui;
        x.Info = info;
        x.Original = original;
        x.Translated = translated;
        waiting.Add(x);
    }

    // TextMesh Pro makes a text smaller by itself, if it is told to (enableAutoSizing), and only as much as needed. It
    // is told to only when the original was inside its space and the translation is not: in many games the space is not
    // the real one (a tiny rectangle with a text that comes out of it on every side), and those stay as they are.
    // Where the game already does it, but stops too early for the translation, only its limit becomes lower.
    // False if the component has no size yet.
    static bool Fit(object ui, string original, string translated, object info)
    {
        Component component = Component.Of(ui);
        if (!component.CanFit || string.IsNullOrEmpty(translated)) return true;
        Fitted before;
        if (smaller.TryGetValue(info, out before))
        {
            if (before.Text == translated) return true;
            component.Put(ui, before);  // another text: first as the game made it
            smaller.Remove(info);
        }
        if (string.IsNullOrEmpty(original) || original == translated) return true;
        float width, height;
        if (!component.HasSpace(ui)) return true;
        if (!component.Space(ui, out width, out height)) return false;
        Fitted game = component.Now(ui);
        game.Ui = ui;
        game.Info = info;
        game.Text = translated;
        float smallest = game.Size * Smallest;
        if (game.Auto)
        {
            smallest = game.Largest * Smallest;
            if (game.Smallest <= smallest) return true;
            // the measures are those of the largest size: a space larger in proportion is the same as a smaller text
            width *= game.Largest / game.Smallest;
            height *= game.Largest / game.Smallest;
        }
        // (the translation is measured last: measuring leaves the text in the component's memory, and some versions of
        // TextMesh Pro would draw that one)
        bool was = component.Inside(ui, original, width, height);
        bool still = component.Inside(ui, translated, width, height);
        if (!was || still) return true;
        component.MakeSmaller(ui, game, smallest);
        if (smaller.Count >= Remembered) smaller.Clear();
        smaller[info] = game;
        watched.Add(game);
        return true;
    }

    // --- the components, by name ------------------------------------------------------------------------------------

    class Component
    {
        PropertyInfo text, direction, kerning;
        // of the old UnityEngine.UI.Text, which goes to a new line starting from the left
        PropertyInfo transform, rectangle, rectangleWidth, overflow, generator, scale;
        MethodInfo settings, preferredWidth;
        // of TextMesh Pro, to make a text smaller
        PropertyInfo auto, size, smallest, largest, margin, wraps, wrapping, overflowing, rectangleHeight;
        MethodInfo preferred;

        public static Component Of(object ui)
        {
            Type type = ui.GetType();
            Component c;
            if (components.TryGetValue(type, out c)) return c;
            c = new Component();
            c.text = Property(type, "text");
            // (IL2CPP: if the game was built without the unused property, its field is still there)
            c.direction = Property(type, "isRightToLeftText");
            if (c.direction == null || !c.direction.CanWrite) c.direction = Property(type, "m_isRightToLeft");
            if (c.direction != null && !c.direction.CanWrite) c.direction = null;
            c.kerning = Property(type, "enableKerning");
            if (c.kerning == null || !c.kerning.CanWrite) c.kerning = Property(type, "m_enableKerning");
            if (c.kerning != null && !c.kerning.CanWrite) c.kerning = null;
            for (Type t = type; t != null; t = t.BaseType)
            {
                if (t.FullName == "UnityEngine.UI.Text") c.Old(t);
                if (t.FullName == "TMPro.TMP_Text") c.TextMeshPro(t);
            }
            components[type] = c;
            return c;
        }

        static PropertyInfo Property(Type type, string name)
        {
            for (Type t = type; t != null; t = t.BaseType)
            {
                PropertyInfo p = t.GetProperty(name, BindingFlags.Instance | BindingFlags.Public
                                                     | BindingFlags.DeclaredOnly);
                if (p != null && p.CanRead) return p;
            }
            return null;
        }

        void Old(Type type)
        {
            transform = Property(type, "rectTransform");
            rectangle = transform == null ? null : Property(transform.PropertyType, "rect");
            rectangleWidth = rectangle == null ? null : Property(rectangle.PropertyType, "width");
            overflow = Property(type, "horizontalOverflow");
            generator = Property(type, "cachedTextGeneratorForLayout");
            scale = Property(type, "pixelsPerUnit");
            settings = type.GetMethod("GetGenerationSettings");
            preferredWidth = generator == null ? null : generator.PropertyType.GetMethod("GetPreferredWidth");
        }

        void TextMeshPro(Type type)
        {
            auto = Property(type, "enableAutoSizing");
            size = Property(type, "fontSize");
            smallest = Property(type, "fontSizeMin");
            largest = Property(type, "fontSizeMax");
            margin = Property(type, "margin");
            wraps = Property(type, "enableWordWrapping");
            wrapping = Property(type, "textWrappingMode");  // (since Unity 2023.2)
            overflowing = Property(type, "overflowMode");
            transform = Property(type, "rectTransform");
            rectangle = transform == null ? null : Property(transform.PropertyType, "rect");
            rectangleWidth = rectangle == null ? null : Property(rectangle.PropertyType, "width");
            rectangleHeight = rectangle == null ? null : Property(rectangle.PropertyType, "height");
            preferred = type.GetMethod("GetPreferredValues",
                                       new Type[] { typeof(string), typeof(float), typeof(float) });
        }

        public bool CanFit
        {
            get
            {
                return preferred != null && rectangleHeight != null && (wraps != null || wrapping != null)
                    && auto != null && auto.CanWrite && size != null && size.CanWrite
                    && smallest != null && smallest.CanWrite && largest != null && largest.CanWrite;
            }
        }

        public Fitted Now(object ui)
        {
            Fitted now = new Fitted();
            now.Auto = (bool)auto.GetValue(ui, null);
            now.Size = (float)size.GetValue(ui, null);
            now.Smallest = (float)smallest.GetValue(ui, null);
            now.Largest = (float)largest.GetValue(ui, null);
            return now;
        }

        public void MakeSmaller(object ui, Fitted game, float minimum)
        {
            smallest.SetValue(ui, minimum, null);
            if (game.Auto) return;
            largest.SetValue(ui, game.Size, null);
            auto.SetValue(ui, true, null);
        }

        // As the game made it. If in the meantime the game has chosen another size, that one stays: we see it when it
        // is not one of those that TextMesh Pro can choose by itself, or when the game has turned off the resizing.
        public void Put(object ui, Fitted game)
        {
            float low = (float)smallest.GetValue(ui, null), high = (float)largest.GetValue(ui, null);
            smallest.SetValue(ui, game.Smallest, null);
            if (game.Auto) return;
            float now = (float)size.GetValue(ui, null);
            bool chosen = now > 0 && (!(bool)auto.GetValue(ui, null) || now < low - 0.01f || now > high + 0.01f);
            auto.SetValue(ui, false, null);
            largest.SetValue(ui, game.Largest, null);
            size.SetValue(ui, chosen ? now : game.Size, null);
        }

        // False if the rest of a text that is too long goes elsewhere (scrolling, pages).
        public bool HasSpace(object ui)
        {
            return overflowing == null || Convert.ToInt32(overflowing.GetValue(ui, null)) <= 3;
        }

        // The space of the text; false if it has none (yet).
        public bool Space(object ui, out float width, out float height)
        {
            width = height = 0;
            object at = transform.GetValue(ui, null);
            if (at == null) return false;
            object space = rectangle.GetValue(at, null);
            width = (float)rectangleWidth.GetValue(space, null);
            height = (float)rectangleHeight.GetValue(space, null);
            if (margin != null)
            {
                object sides = margin.GetValue(ui, null);
                width -= Number(sides, "x") + Number(sides, "z");
                height -= Number(sides, "y") + Number(sides, "w");
            }
            return width > 1 && height > 1;
        }

        static float Number(object vector, string name)
        {
            FieldInfo field = vector.GetType().GetField(name);
            if (field != null) return (float)field.GetValue(vector);
            return (float)vector.GetType().GetProperty(name).GetValue(vector, null);
        }

        // True if the text, at the size chosen by the game (the largest one, if it resizes the text), stays inside.
        public bool Inside(object ui, string words, float width, float height)
        {
            const float endless = 32767, almost = 1.02f;
            bool lines = wrapping != null ? Convert.ToInt32(wrapping.GetValue(ui, null)) % 3 != 0
                : (bool)wraps.GetValue(ui, null);
            // on several lines, also a word longer than the line does not fit: it would be cut in two
            string word = lines ? LongestWord(words) : "";
            bool whole = word == "" || Number(Needed(ui, word, endless, endless), "x") <= width * almost;
            object needed = Needed(ui, words, lines ? width : endless, endless);
            return whole && Number(needed, "y") <= height * almost && (lines || Number(needed, "x") <= width * almost);
        }

        object Needed(object ui, string words, float width, float height)
        {
            return preferred.Invoke(ui, new object[] { words, width, height });
        }

        // Without the tags (<color=red>), and without the alphabets that go to a new line at any letter.
        static string LongestWord(string words)
        {
            string longest = "", word = "";
            bool anywhere = false;
            for (int i = 0; i <= words.Length; i++)
            {
                char c = i < words.Length ? words[i] : ' ';
                int close = c == '<' ? words.IndexOf('>', i) : -1;
                if (close > 0) i = close;
                else if (char.IsWhiteSpace(c))
                {
                    if (!anywhere && word.Length > longest.Length) longest = word;
                    word = "";
                    anywhere = false;
                }
                else
                {
                    word += c;
                    anywhere |= c >= 0x0E00 && (c < 0x1E00 || c > 0x2100);
                }
            }
            return longest;
        }

        public bool CanTurn
        {
            get { return direction != null; }
        }

        public string Text(object ui)
        {
            return text == null || text.PropertyType != typeof(string) ? null : (string)text.GetValue(ui, null);
        }

        // Kerning goes off with the first text from right to left, and stays off. The Arabic fonts of Windows kern by
        // moving the letter too, and TextMesh Pro does not scale that value: the letter ends up in another word.
        public void Turn(object ui, bool right)
        {
            if (right && kerning != null && (bool)kerning.GetValue(ui, null)) kerning.SetValue(ui, false, null);
            if (direction != null && (bool)direction.GetValue(ui, null) != right) direction.SetValue(ui, right, null);
        }

        // The width where the text goes to a new line; 0 if it does not, or if it is not known.
        public float Width(object ui)
        {
            if (rectangleWidth == null || scale == null || settings == null || preferredWidth == null) return 0;
            if (overflow != null && Convert.ToInt32(overflow.GetValue(ui, null)) != 0) return 0;
            object at = transform.GetValue(ui, null);
            float width = at == null ? 0 : (float)rectangleWidth.GetValue(rectangle.GetValue(at, null), null);
            return width > 1 ? width : 0;
        }

        public PatchsmithShaping.Measure Ruler(object ui)
        {
            object size = Activator.CreateInstance(settings.GetParameters()[0].ParameterType);
            object how = settings.Invoke(ui, new object[] { size });
            object with = generator.GetValue(ui, null);
            float units = (float)scale.GetValue(ui, null);
            return delegate(string piece)
            {
                return (float)preferredWidth.Invoke(with, new object[] { piece, how }) / units;
            };
        }
    }
}
