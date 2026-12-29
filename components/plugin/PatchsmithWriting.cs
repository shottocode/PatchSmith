// Patchsmith - writes Arabic, Hebrew and Hindi as they are read in the Unity games translated by XUnity.AutoTranslator
// (plugin for BepInEx 5, and for BepInEx 6 IL2CPP when compiled with -define:IL2CPP).
// Unity's text components draw the characters one by one, from left to right. All the translations pass through one
// method of XUnity, which gives them to the component: there the text is prepared (see PatchsmithShaping.cs) and, with
// TextMesh Pro, the component is told to draw from right to left. The translations in XUnity's cache and in
// Patchsmith's memory stay as they are read: only what goes on the screen changes.
// It writes one line to BepInEx's log, which Patchsmith reads after playing ("Patchsmith writing: ready").
// Compiled by Patchsmith with csc (C# 5) against the game's libraries, only for these languages. The text components
// are reached by name: the libraries of an IL2CPP game do not exist yet when Patchsmith compiles.
using System;
using System.Collections.Generic;
using System.Reflection;
using BepInEx;
using HarmonyLib;
#if IL2CPP
using BepInEx.Unity.IL2CPP;
#endif

[BepInPlugin("patchsmith.writing", "Patchsmith writing", "1.0.0")]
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

static class Writing
{
    const BindingFlags All = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    const int Remembered = 20000;

    static Action<string> warn;
    static int warnings;
    static MethodInfo setTranslatedText;
    static PropertyInfo translatedText;
    // {prepared text: the text as it is read}: the game may copy what it finds in a component into another one
    static readonly Dictionary<string, string> made = new Dictionary<string, string>();
    // {text: prepared}, for each of the two ways of drawing (some components ask for it at every frame)
    static readonly Dictionary<string, string> forRight = new Dictionary<string, string>();
    static readonly Dictionary<string, string> forLeft = new Dictionary<string, string>();
    static readonly Dictionary<Type, Component> components = new Dictionary<Type, Component>();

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
            setTranslatedText = Method(plugin, "SetTranslatedText", "ui", "translatedText", "originalText", "info");
            MethodInfo setText = Method(plugin, "SetText", "ui", "text", "isTranslated", "originalText", "info");
            MethodInfo changed = Method(plugin, "TranslateOrQueueWebJob", "ui", "text", "ignoreComponentState", "info");
            Harmony harmony = new Harmony("patchsmith.writing");
            harmony.Patch(setTranslatedText, Own("BeforeTranslation"));
            harmony.Patch(setText, Own("BeforeText"));
            harmony.Patch(changed, Own("BeforeGameText"));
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
    static void BeforeTranslation(object ui, ref string translatedText)
    {
        try
        {
            translatedText = Prepare(ui, translatedText);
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

    // --- the components, by name ------------------------------------------------------------------------------------

    class Component
    {
        PropertyInfo text, direction, kerning;
        // of the old UnityEngine.UI.Text, which goes to a new line starting from the left
        PropertyInfo transform, rectangle, rectangleWidth, overflow, generator, scale;
        MethodInfo settings, preferredWidth;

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
                if (t.FullName == "UnityEngine.UI.Text") c.Old(t);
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
