// Patchsmith - the texts that a Unity game changes many times in a moment (part of PatchsmithWriting.cs): a dialogue
// written one letter at a time, a counter that runs.
// XUnity asks for the translation of a text that has stopped changing for a moment. With Patchsmith's translator that
// moment is short (EnableShortDelay, a tenth of a second), so that the new texts are translated soon: a dialogue
// written more slowly than that would be asked for at every letter, and each piece translated as if it were a sentence.
// Here the components whose text changes this way are recognized, and only those wait as long as XUnity does by itself
// (Pause). Nothing else changes: what is on the screen is left to XUnity.
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

static partial class Writing
{
    const float Pause = 0.9f;  // seconds: XUnity's own wait
    // after so many quick changes a component is restless, after so many slow ones it no longer is
    const int Quick = 2, Slow = 3, FirstLetters = 3, Followed = 5000;

    class Changes
    {
        public string Text = "";
        public int When, Quick, Slow;
        public bool Restless;
    }

    static bool following, someRestless;
    static readonly Dictionary<object, Changes> changes = new Dictionary<object, Changes>();

    static void StartTyping(Type plugin, Harmony harmony)
    {
        harmony.Patch(Method(plugin, "WaitForTextStablization", "ui", "info", "delay", "maxTries", "currentTries",
                             "onTextStabilized", "onMaxTriesExceeded"), Own("BeforeWait"));
        following = true;
    }

    // IEnumerator WaitForTextStablization(object ui, TextTranslationInfo info, float delay, ...): XUnity starts to wait
    // for a text to stop changing.
    static void BeforeWait(object info, ref float delay)
    {
        Changes c;
        if (delay >= Pause || info == null || !changes.TryGetValue(info, out c)) return;
        // (in a game that writes this way, the first letters of a new component are the beginning of a text too)
        if (c.Restless || someRestless && c.Text.Length <= FirstLetters || HasHidden(c.Text)) delay = Pause;
    }

    // The game has changed a text (see BeforeGameText).
    static void Follow(string now, object info)
    {
        int time = Environment.TickCount;
        Changes c;
        if (!changes.TryGetValue(info, out c))
        {
            if (changes.Count >= Followed) changes.Clear();
            changes[info] = c = new Changes();
            c.Text = now;
            c.When = time;
            return;
        }
        if (now == c.Text || now == (string)translatedText.GetValue(info, null)) return;
        bool other = !SameLetters(c.Text, now);  // ("Loading.", "Loading..": few texts, soon all translated)
        c.Text = now;
        if (!other) return;
        bool quick = unchecked(time - c.When) < Pause * 1000;
        c.When = time;
        c.Quick = quick ? c.Quick + 1 : 0;
        c.Slow = quick ? 0 : c.Slow + 1;
        if (c.Quick >= Quick) c.Restless = someRestless = true;
        else if (c.Slow >= Slow) c.Restless = false;
    }

    static bool SameLetters(string a, string b)
    {
        int i = 0, k = 0;
        while (true)
        {
            while (i < a.Length && !char.IsLetterOrDigit(a[i])) i++;
            while (k < b.Length && !char.IsLetterOrDigit(b[k])) k++;
            if (i == a.Length || k == b.Length) return i == a.Length && k == b.Length;
            if (a[i++] != b[k++]) return false;
        }
    }

    // Some games give the component the whole sentence at once, with the letters still to come in a color that can't be
    // seen: <color=#00000000>, <#FFF0>, <alpha=#00>.
    static bool HasHidden(string text)
    {
        for (int at = text.IndexOf('#'); at >= 0; at = text.IndexOf('#', at + 1))
        {
            int end = at + 1;
            while (end < text.Length && "0123456789abcdefABCDEF".IndexOf(text[end]) >= 0) end++;
            int digits = end - at - 1;
            if (end == text.Length || text[end] != '>' || text[end - 1] != '0') continue;
            if (digits == 4 || (digits == 2 || digits == 8) && text[end - 2] == '0') return true;
        }
        return false;
    }
}
