// Patchsmith - prepares the texts of the scripts that Unity's text components do not know how to write: they draw one
// character after the other, from left to right. Used by PatchsmithWriting.cs, inside the game; no Unity here, so
// that it can be tested alone (test/test_writing.py).
// - Arabic: the letters take the form they have at that point of the word (Unicode's presentation forms, which the
//   fonts of Windows have) and lam + alef become one letter;
// - Arabic and Hebrew: from right to left, while the numbers and the words in Latin letters keep their direction
//   (a short version of the Unicode bidirectional algorithm, for texts without explicit direction marks);
// - Hindi: the vowel sign i is written before its consonant, although it is stored after it.
// The tags of the texts (<color=red>...</color>) go on covering the same letters.
// C# 5, and only what every .NET has (also the 2.0 of the old Unity games: no LINQ, no HashSet, no Func).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

public static class PatchsmithShaping
{
    // Width of a piece of text, for the components that cannot go to a new line from right to left by themselves.
    public delegate float Measure(string text);

    // --- which texts ------------------------------------------------------------------------------------------

    // Letters of Arabic and Hebrew as they are stored in a text.
    static bool IsStored(char c)
    {
        return c >= '\u05D0' && c <= '\u05F2' || c >= '\u0620' && c <= '\u064A' || c >= '\u0671' && c <= '\u06D3'
            || c >= '\u0750' && c <= '\u077F';
    }

    // The forms ready to be drawn (also those of Hebrew with its points).
    static bool IsForm(char c)
    {
        return c >= '\uFB1D' && c <= '\uFDFF' || c >= '\uFE70' && c <= '\uFEFC';
    }

    static bool IsRightToLeft(char c)
    {
        return IsStored(c) || IsForm(c) || c == '\u061B' || c == '\u061F' || c == '\u05BE';
    }

    public static bool RightToLeft(string text)
    {
        foreach (char c in text ?? "")
            if (IsStored(c) || IsForm(c)) return true;
        return false;
    }

    // True if the text has to be prepared: letters of Arabic or Hebrew as they are stored, or a Hindi i to move.
    public static bool NeedsWork(string text)
    {
        foreach (char c in text ?? "")
            if (IsStored(c) || c == VowelI) return true;
        return false;
    }

    // True if the text is written (mostly) in one of these scripts, and not only quoting a word of it.
    public static bool Mostly(string text)
    {
        int own = 0, others = 0;
        foreach (char c in text ?? "")
        {
            if (IsStored(c) || IsForm(c) || IsDevanagari(c)) own++;
            else if (char.IsLetter(c)) others++;
        }
        return own > 0 && own >= others;
    }

    // --- Hindi ------------------------------------------------------------------------------------------------

    const char VowelI = '\u093F', Nukta = '\u093C';

    static bool IsDevanagari(char c)
    {
        return c >= '\u0900' && c <= '\u097F';
    }

    static bool IsConsonant(char c)
    {
        return c >= '\u0915' && c <= '\u0939' || c >= '\u0958' && c <= '\u095F' || c >= '\u0978' && c <= '\u097F';
    }

    // Without the font's own rules the consonants of a group stay separate, with the sign that joins them (virama) in
    // sight: then the i goes before the last one of the group.
    public static string Hindi(string text)
    {
        if (text.IndexOf(VowelI) < 0) return text;
        StringBuilder b = new StringBuilder(text.Length);
        foreach (char c in text)
        {
            int at = b.Length - 1;
            if (c == VowelI && at > 0 && b[at] == Nukta) at--;
            if (c == VowelI && at >= 0 && IsConsonant(b[at])) b.Insert(at, c);
            else b.Append(c);
        }
        return b.ToString();
    }

    // --- a text in pieces: characters, each one with the tags that cover it --------------------------------------

    class Style
    {
        public string Open, Close;
    }

    class Unit
    {
        public string Text;
        public List<Style> Styles;
        public char Kind;       // R right to left, L left to right, N number, S space, O other, '\n' new line
        public bool Apart;      // not joined to the letter before it (zero width non-joiner)
    }

    class Tag
    {
        public int Start, End;  // in the text
        public string Name;
        public bool Closing, Known;
        public Style Style;     // null: a tag on its own (e.g. a picture), or text that only looks like a tag
        public bool Alone;
    }

    // Tags that cover the text up to the closing one, or up to the end of the text if it is missing...
    static readonly string[] Covering =
    {
        "b", "i", "u", "s", "color", "size", "font", "font-weight", "mark", "sub", "sup", "smallcaps", "allcaps",
        "uppercase", "lowercase", "cspace", "mspace", "voffset", "link", "style", "nobr", "gradient", "rotate",
        "material"
    };
    // ...and tags that stand alone.
    static readonly string[] Single =
    {
        "sprite", "space", "pos", "page", "quad", "alpha", "align", "indent", "line-height", "line-indent", "margin",
        "margin-left", "margin-right", "width", "noparse"
    };

    static List<Tag> Tags(string text)
    {
        List<Tag> all = new List<Tag>(), open = new List<Tag>();
        for (int i = 0; i < text.Length; i++)
        {
            if (text[i] != '<') continue;
            int end = i + 1;
            while (end < text.Length && text[end] != '>' && text[end] != '<' && text[end] != '\n') end++;
            if (end >= text.Length || text[end] != '>') continue;
            Tag t = new Tag();
            t.Start = i;
            t.End = end + 1;
            int p = i + 1;
            if (p < end && text[p] == '/')
            {
                t.Closing = true;
                p++;
            }
            int q = p;
            while (q < end && (text[q] < '\u0080' && char.IsLetterOrDigit(text[q]) || text[q] == '-' || text[q] == '#'))
                q++;
            t.Name = text.Substring(p, q - p).ToLowerInvariant();
            if (t.Name.Length == 0 || !(t.Name[0] == '#' || char.IsLetter(t.Name[0]))) continue;
            if (t.Name[0] == '#') t.Name = "color";
            bool value = q < end;  // <name=value>, <name attribute=value>
            if (value && text[q] != '=' && text[q] != ' ' && text[q] != '/') continue;
            t.Known = t.Name == "br" || Array.IndexOf(Covering, t.Name) >= 0 || Array.IndexOf(Single, t.Name) >= 0;
            t.Alone = value;
            all.Add(t);
            i = end;
            if (!t.Closing)
            {
                open.Add(t);
                continue;
            }
            for (int k = open.Count - 1; k >= 0; k--)
            {
                if (open[k].Name != t.Name) continue;
                Style s = new Style();
                s.Open = text.Substring(open[k].Start, open[k].End - open[k].Start);
                s.Close = text.Substring(t.Start, t.End - t.Start);
                open[k].Style = t.Style = s;
                open.RemoveAt(k);
                break;
            }
        }
        foreach (Tag t in open)
        {
            if (Array.IndexOf(Covering, t.Name) < 0) continue;
            t.Style = new Style();
            t.Style.Open = text.Substring(t.Start, t.End - t.Start);
            t.Style.Close = "</" + t.Name + ">";
        }
        return all;
    }

    // Points of Hebrew and vowel signs of Arabic (texts are normally written without them, and here they would end up
    // on the wrong letter), and the invisible marks of direction.
    static bool IsDropped(char c)
    {
        return c >= '\u0591' && c <= '\u05BD' || c >= '\u05BF' && c <= '\u05C7' && c != '\u05C0' && c != '\u05C3'
            && c != '\u05C6' || c >= '\u064B' && c <= '\u065F' || c == '\u0670' || c == '\u061C'
            || c >= '\u200C' && c <= '\u200F' || c >= '\u202A' && c <= '\u202E' || c >= '\u2066' && c <= '\u2069'
            || c == '\uFEFF';
    }

    static List<Unit> Units(string text)
    {
        List<Unit> units = new List<Unit>();
        List<Tag> tags = Tags(text);
        List<Style> now = new List<Style>();
        int next = 0;
        bool apart = false;
        for (int i = 0; i < text.Length; i++)
        {
            string piece = null;
            char kind = 'O';
            if (next < tags.Count && tags[next].Start == i)
            {
                Tag t = tags[next++];
                if (t.Style != null)
                {
                    now = new List<Style>(now);  // (the characters before keep their own list)
                    if (t.Closing) now.Remove(t.Style);
                    else now.Add(t.Style);
                    i = t.End - 1;
                    continue;
                }
                if (t.Known && t.Closing && t.Name != "br")  // it closes nothing
                {
                    i = t.End - 1;
                    continue;
                }
                if (t.Known || t.Alone)
                {
                    piece = text.Substring(t.Start, t.End - t.Start);
                    kind = t.Name == "br" ? '\n' : 'O';
                    i = t.End - 1;
                }
            }
            if (piece == null)
            {
                char c = text[i];
                if (IsDropped(c))
                {
                    apart = apart || c == '\u200C';
                    continue;
                }
                if (c == '\r') continue;
                if (char.IsHighSurrogate(c) && i + 1 < text.Length && char.IsLowSurrogate(text[i + 1]))
                {
                    piece = text.Substring(i, 2);
                    i++;
                }
                else
                {
                    if (units.Count > 0 && CharUnicodeInfo.GetUnicodeCategory(c) == UnicodeCategory.NonSpacingMark)
                    {
                        units[units.Count - 1].Text += c;  // an accent goes with its letter
                        continue;
                    }
                    piece = c.ToString();
                    kind = c == '\n' ? '\n' : char.IsWhiteSpace(c) ? 'S' : IsRightToLeft(c) ? 'R'
                        : char.IsDigit(c) ? 'N' : char.IsLetter(c) ? 'L' : 'O';
                }
            }
            Unit u = new Unit();
            u.Text = piece;
            u.Kind = kind;
            u.Styles = now;
            u.Apart = apart;
            apart = false;
            units.Add(u);
        }
        return units;
    }

    static string Join(List<Unit> units)
    {
        StringBuilder b = new StringBuilder();
        List<Style> open = new List<Style>();
        foreach (Unit u in units)
        {
            Switch(b, open, u.Styles);
            b.Append(u.Text);
        }
        Switch(b, open, new List<Style>());
        return b.ToString();
    }

    // Closes the tags that do not cover the next character and opens those that do.
    static void Switch(StringBuilder b, List<Style> open, List<Style> wanted)
    {
        int same = 0;
        while (same < open.Count && same < wanted.Count && open[same] == wanted[same]) same++;
        for (int k = open.Count - 1; k >= same; k--) b.Append(open[k].Close);
        open.RemoveRange(same, open.Count - same);
        for (int k = same; k < wanted.Count; k++)
        {
            b.Append(wanted[k].Open);
            open.Add(wanted[k]);
        }
    }

    // --- the forms of the Arabic letters ---------------------------------------------------------------------------

    const char Lam = '\u0644', Tatweel = '\u0640';
    // letter, its first form (alone, at the end, and for those that join the next one also at the start and in the
    // middle), number of forms
    static readonly int[] Letters =
    {
        0x621, 0xFE80, 1, 0x622, 0xFE81, 2, 0x623, 0xFE83, 2, 0x624, 0xFE85, 2, 0x625, 0xFE87, 2, 0x626, 0xFE89, 4,
        0x627, 0xFE8D, 2, 0x628, 0xFE8F, 4, 0x629, 0xFE93, 2, 0x62A, 0xFE95, 4, 0x62B, 0xFE99, 4, 0x62C, 0xFE9D, 4,
        0x62D, 0xFEA1, 4, 0x62E, 0xFEA5, 4, 0x62F, 0xFEA9, 2, 0x630, 0xFEAB, 2, 0x631, 0xFEAD, 2, 0x632, 0xFEAF, 2,
        0x633, 0xFEB1, 4, 0x634, 0xFEB5, 4, 0x635, 0xFEB9, 4, 0x636, 0xFEBD, 4, 0x637, 0xFEC1, 4, 0x638, 0xFEC5, 4,
        0x639, 0xFEC9, 4, 0x63A, 0xFECD, 4, 0x641, 0xFED1, 4, 0x642, 0xFED5, 4, 0x643, 0xFED9, 4, 0x644, 0xFEDD, 4,
        0x645, 0xFEE1, 4, 0x646, 0xFEE5, 4, 0x647, 0xFEE9, 4, 0x648, 0xFEED, 2, 0x649, 0xFEEF, 2, 0x64A, 0xFEF1, 4,
        // of Persian and Urdu, and used for foreign names
        0x671, 0xFB50, 2, 0x679, 0xFB66, 4, 0x67E, 0xFB56, 4, 0x686, 0xFB7A, 4, 0x688, 0xFB88, 2, 0x691, 0xFB8C, 2,
        0x698, 0xFB8A, 2, 0x6A4, 0xFB6A, 4, 0x6A9, 0xFB8E, 4, 0x6AF, 0xFB92, 4, 0x6BA, 0xFB9E, 2, 0x6BE, 0xFBAA, 4,
        0x6C1, 0xFBA6, 4, 0x6CC, 0xFBFC, 4, 0x6D2, 0xFBAE, 2
    };
    static readonly Dictionary<char, int> Row = Rows();

    static Dictionary<char, int> Rows()
    {
        Dictionary<char, int> rows = new Dictionary<char, int>();
        for (int i = 0; i < Letters.Length; i += 3) rows[(char)Letters[i]] = i;
        return rows;
    }

    static int Forms(char c)
    {
        int row;
        return c == Tatweel ? 4 : Row.TryGetValue(c, out row) ? Letters[row + 2] : 0;
    }

    static List<Unit> Shape(List<Unit> units)
    {
        List<Unit> shaped = new List<Unit>();
        bool joins = false;  // the letter before joins the next one
        for (int i = 0; i < units.Count; i++)
        {
            Unit u = units[i];
            char c = u.Text[0];
            int forms = Forms(c);
            if (forms == 0)
            {
                joins = false;
                shaped.Add(u);
                continue;
            }
            bool before = joins && !u.Apart && forms > 1;
            Unit next = i + 1 < units.Count ? units[i + 1] : null;
            char n = next == null || next.Apart ? '\0' : next.Text[0];
            int alef = c == Lam ? "\u0622\u0623\u0625\u0627".IndexOf(n) : -1;
            if (alef >= 0)
            {
                u.Text = ((char)(0xFEF5 + 2 * alef + (before ? 1 : 0))).ToString();
                joins = false;
                i++;
            }
            else
            {
                bool after = forms == 4 && Forms(n) > 1;
                if (c != Tatweel)
                    u.Text = ((char)(Letters[Row[c] + 1] + (after ? 2 : 0) + (before ? 1 : 0))).ToString();
                joins = forms == 4;
            }
            shaped.Add(u);
        }
        return shaped;
    }

    // --- the order ------------------------------------------------------------------------------------------------

    const string Opening = "([{<\u00AB\u2039", Ending = ")]}>\u00BB\u203A";

    // Where the piece is among these characters, or -1.
    static int In(string characters, Unit u)
    {
        return u.Text.Length == 1 ? characters.IndexOf(u.Text[0]) : -1;
    }

    // Numbers with what belongs to them: +10%, 12:30, 1.500, 3/5, 10-20, $5, x2.
    static void Numbers(List<Unit> line)
    {
        for (int i = 0; i < line.Count; i++)
        {
            if (line[i].Kind != 'N') continue;
            if (i > 0 && line[i - 1].Kind == 'O' && In("+-\u2212\u00B1\u00D7#$\u20AC\u00A3\u00A5", line[i - 1]) >= 0)
                line[i - 1].Kind = 'N';
            while (i + 1 < line.Count)
            {
                if (line[i + 1].Kind == 'N')
                {
                    i++;
                }
                else if (i + 2 < line.Count && line[i + 1].Kind == 'O' && line[i + 2].Kind == 'N'
                         && In(".,:/-\u2013\u00D7'\u066B\u066C", line[i + 1]) >= 0)
                {
                    line[i + 1].Kind = 'N';
                    i += 2;
                }
                else break;
            }
            while (i + 1 < line.Count && line[i + 1].Kind == 'O'
                   && In("%\u066A\u2030\u00B0$\u20AC\u00A3+", line[i + 1]) >= 0)
                line[++i].Kind = 'N';
        }
    }

    // Decides the direction of everything in the line: afterwards every Kind is R, L or N.
    static void Directions(List<Unit> line)
    {
        Numbers(line);
        bool any = false;
        char strong = 'R';
        foreach (Unit u in line)
        {
            if (u.Kind == 'R') any = true;
            if (u.Kind == 'R' || u.Kind == 'L') strong = u.Kind;
            else if (u.Kind == 'N' && strong == 'L') u.Kind = 'L';  // "Level 12"
        }
        if (!any)  // a line without Arabic or Hebrew (a name, a score) stays as it is
        {
            foreach (Unit u in line) u.Kind = 'L';
            return;
        }
        Brackets(line);
        for (int i = 0; i < line.Count; i++)
        {
            if (line[i].Kind != 'S' && line[i].Kind != 'O') continue;
            int end = i;
            while (end < line.Count && (line[end].Kind == 'S' || line[end].Kind == 'O')) end++;
            bool left = i > 0 && line[i - 1].Kind == 'L' && end < line.Count && line[end].Kind == 'L';
            for (; i < end; i++) line[i].Kind = left ? 'L' : 'R';
            i--;
        }
    }

    // The two brackets of a pair go the same way: "Dokimon (Quest)" is one thing.
    static void Brackets(List<Unit> line)
    {
        List<int> open = new List<int>();
        for (int i = 0; i < line.Count; i++)
        {
            if (line[i].Kind != 'O') continue;
            if (In(Opening, line[i]) >= 0) open.Add(i);
            int which = In(Ending, line[i]);
            for (int k = open.Count - 1; which >= 0 && k >= 0; k--)
            {
                int start = open[k];
                if (line[start].Text[0] != Opening[which]) continue;
                bool left = false, right = false;
                for (int j = start + 1; j < i; j++)
                {
                    left = left || line[j].Kind == 'L';
                    right = right || line[j].Kind == 'R';
                }
                if (left || right)
                {
                    char before = 'R';
                    for (int j = start - 1; j >= 0; j--)
                    {
                        if (line[j].Kind == 'S' || line[j].Kind == 'O') continue;
                        before = line[j].Kind;
                        break;
                    }
                    line[start].Kind = line[i].Kind = !right && before == 'L' ? 'L' : 'R';
                }
                open.RemoveRange(k, open.Count - k);
                break;
            }
        }
    }

    // The line for something that draws from right to left: what goes from left to right is turned around.
    static List<Unit> Turned(List<Unit> line)
    {
        Directions(line);
        List<Unit> turned = new List<Unit>(line.Count);
        for (int i = 0; i < line.Count; i++)
        {
            if (line[i].Kind == 'R')
            {
                int opening = In(Opening, line[i]), ending = In(Ending, line[i]);
                if (opening >= 0) line[i].Text = Ending[opening].ToString();
                else if (ending >= 0) line[i].Text = Opening[ending].ToString();
                turned.Add(line[i]);
                continue;
            }
            int end = i;
            while (end < line.Count && line[end].Kind != 'R') end++;
            for (int k = end - 1; k >= i; k--) turned.Add(line[k]);
            i = end - 1;
        }
        return turned;
    }

    static List<List<Unit>> Lines(List<Unit> units)
    {
        List<List<Unit>> lines = new List<List<Unit>>();
        lines.Add(new List<Unit>());
        foreach (Unit u in units)
        {
            lines[lines.Count - 1].Add(u);
            if (u.Kind == '\n') lines.Add(new List<Unit>());
        }
        return lines;
    }

    // Takes the new line (or <br>) away from the end of the line, to put it back after the change of order.
    static Unit WithoutEnd(List<Unit> line)
    {
        if (line.Count == 0 || line[line.Count - 1].Kind != '\n') return null;
        Unit end = line[line.Count - 1];
        line.RemoveAt(line.Count - 1);
        return end;
    }

    // --- the two ways of showing a text ------------------------------------------------------------------------------

    // For the components that can draw from right to left (TextMesh Pro with isRightToLeftText): they also go to a new
    // line by themselves.
    public static string ForRightToLeft(string text)
    {
        List<Unit> all = new List<Unit>();
        foreach (List<Unit> line in Lines(Shape(Units(text))))
        {
            Unit end = WithoutEnd(line);
            all.AddRange(Turned(line));
            if (end != null) all.Add(end);
        }
        return Join(all);
    }

    // For the others: in the order in which it is drawn, from left to right. They would go to a new line starting from
    // the end of the sentence, so with measure and width the lines are divided here.
    public static string ForLeftToRight(string text, Measure measure, float width)
    {
        List<Unit> all = new List<Unit>();
        foreach (List<Unit> whole in Lines(Shape(Units(text))))
        {
            Unit end = WithoutEnd(whole);
            List<List<Unit>> parts = measure == null ? null : Divide(whole, measure, width);
            if (parts == null)
            {
                parts = new List<List<Unit>>();
                parts.Add(whole);
            }
            for (int i = 0; i < parts.Count; i++)
            {
                List<Unit> turned = Turned(parts[i]);
                turned.Reverse();
                all.AddRange(turned);
                if (i + 1 == parts.Count) continue;
                Unit wrap = new Unit();
                wrap.Text = "\n";
                wrap.Styles = turned.Count > 0 ? turned[turned.Count - 1].Styles : new List<Style>();
                all.Add(wrap);
            }
            if (end != null) all.Add(end);
        }
        return Join(all);
    }

    static string Plain(List<Unit> line, int start, int end)
    {
        StringBuilder b = new StringBuilder();
        for (int i = start; i < end; i++)
            if (line[i].Text[0] != '<' || line[i].Text.Length == 1) b.Append(line[i].Text);
        return b.ToString();
    }

    // The line in pieces no wider than width, divided at the spaces (a longer word stays whole).
    static List<List<Unit>> Divide(List<Unit> line, Measure measure, float width)
    {
        List<List<Unit>> parts = new List<List<Unit>>();
        int start = 0, fits = -1;
        for (int i = 0; i <= line.Count; i++)
        {
            if (i < line.Count && line[i].Kind != 'S') continue;
            if (fits > start && measure(Plain(line, start, i)) > width)
            {
                parts.Add(line.GetRange(start, fits - start));
                start = fits + 1;  // the space is where the line ends
            }
            fits = i;
        }
        parts.Add(line.GetRange(start, line.Count - start));
        return parts;
    }
}
