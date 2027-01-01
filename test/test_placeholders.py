"""Test of the protection of placeholders and game codes (text.protect), shared by all engines.

Usage: python -I test/test_placeholders.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import project, text  # noqa: E402

CASES = [
    # (text, expected placeholders)
    ("Press [Input:12] to jump\\nand {0} times", ["[Input:12]", "\\n", "{0}"]),  # \n written as text
    ("[Button:LeftStick] to navigate", ["[Button:LeftStick]"]),
    ("[x] heroes slain by [y]", ["[x]", "[y]"]),
    ("Line one\\nLine two", ["\\n"]),  # the word after \n is still to be translated
    ("\\C[3]Red\\C[0] text \\N[1] and \\n[2] and \\G", ["\\C[3]", "\\C[0]", "\\N[1]", "\\n[2]", "\\G"]),  # RPG Maker
    ("\\nc<Harold>Hello there!", ["\\nc", "<Harold>"]),  # name in the name box (Yanfly)
    ("\\nr<\\N[2]>Hi", ["\\nr", "<\\N[2]>"]),
    ("%1 took %2 damage! 100% sure", ["%1", "%2"]),  # values of the battle messages
    ("\\C[\\V[12]]Red\\{big\\} \\FS[20]and \\I[5]\\!", ["\\C[\\V[12]]", "\\{", "\\}", "\\FS[20]", "\\I[5]",
                                                          "\\!"]),
    ("Saved to C:\\new\\test\\readme.txt ok", ["C:\\new\\test\\readme.txt"]),  # whole path
    ("%APPDATA%\\roaming\\temp here", ["%APPDATA%\\roaming\\temp"]),
    ("Option A:\\nNext", ["\\n"]),
    ("Can be interrupted;-;Knocks back", [";-;"]),
    ("Hello %s, you have %d coins", ["%s", "%d"]),
    ("[Note: read me] and [12:30]", []),  # bracketed text with spaces or numbers: it is translated
    ("Hey /name/. Got /curr/ dosh", ["/name/", "/curr/"]),  # codes between slashes (GameMaker/Dokimon)
    ("worldly governors/n/worldly governors", ["/n/"]),
    ("either/or and 1/2/3", []),  # ordinary slashes: they are translated
    ("both gain [yellow1]{0}[/c] HP", ["[yellow1]", "{0}", "[/c]"]),  # Scribble tags (GameMaker), closing tag too
    ("[ftAlkhemikalSh]A game by[/f] and [/] end", ["[ftAlkhemikalSh]", "[/f]", "[/]"]),
    # Ren'Py: variables with a conversion or an element, tags with values, old substitutions, literal brackets
    ("Hi [name!t], take [bag[0].name] and [points:.2f]", ["[name!t]", "[bag[0].name]", "[points:.2f]"]),
    ("{b}Wait{/b}{w=0.5} for {color=#fff}it{/color}{nw}",
     ["{b}", "{/b}", "{w=0.5}", "{color=#fff}", "{/color}", "{nw}"]),
    ("{font=fonts/A very long folder name/A very long name of a font file.ttf}Title{/font}",
     ["{font=fonts/A very long folder name/A very long name of a font file.ttf}", "{/font}"]),
    ("Welcome %(name)s, day %(day)02d", ["%(name)s", "%(day)02d"]),
    ("Press [[Enter] to start", ["[["]),
    ("I could not find ['him' if victim == 'butler' else 'her'].", ["['him' if victim == 'butler' else 'her']"]),
    ("[Leave now if you can, or stay]", []),
    # Minecraft: colors after a section sign, icons with a name between colons; not the hours and the smileys
    ("\u00a7eTake it\u00a7r with :_input_key.use: or :horse_ride:",
     ["\u00a7e", "\u00a7r", ":_input_key.use:", ":horse_ride:"]),
    ("See \u00a712 of the contract", []),
    ("From 10:30_ to 11:30: wait :here: friend :)", []),
    ("Take the [[Sword]] now", ["[Sword]"]),  # a link between two brackets (web games): its name stays as it is
    # plurals (see plurals): Unity's smart strings, Unreal, ICU; the forms are to be translated
    ("Found {count:plural:one golden coin|{} golden coins} here", ["{count:plural:", "|", "{}", "}"]),
    ("{0:choose(1|2):one sword|two swords}", ["{0:choose(1|2):", "|", "}"]),
    ("{x:cond:>=10?a lot|>0?a few|none} left", ["{x:cond:>=10?", "|>0?", "|", "}"]),
    ("{0:yes, sir|no}", ["{0:", "|", "}"]),
    ("{items:list:{}|, |, and } found", ["{items:list:", "{}", "|, ", "|, ", " }"]),
    ("{Count}|plural(one=apple,other=apples) left", ["{Count}", "|plural(one=", ",other=", ")"]),
    ("{Who}|gender(he,she) is here", ["{Who}", "|gender(", ",", ")"]),
    ("{n, plural, =0 {no apples} one {# apple} other {# apples}}",
     ["{n, plural, =0 {", "} one {", "#", "} other {", "#", "}}"]),
    ("{who, select, male {He has {n, plural, one {# coin} other {# coins}}} other {They left}}",
     ["{who, select, male {", "{n, plural, one {", "#", "} other {", "#", "}}", "} other {", "}}"]),
    # a tag with a group inside is a tag
    ("<color={0:plural:green|red}>Life</color>", ["<color={0:plural:green|red}>", "</color>"]),
    ("[color={hp:low|high}]{n:plural:a coin|coins}[/color]",
     ["[color={hp:low|high}]", "{n:plural:", "|", "}", "[/color]"]),
    ("{0:N2} gold of {player name}, {{A:b|c}} and {a|b}", ["{0:N2}", "{player name}", "{{A:b|c}}", "{a|b}"]),
]
COINS = "Found {count:plural:one golden coin|{} golden coins} here, {0}"
TRANSLATED = [  # (answer of the translator, what goes into the game: None if the game could not read it)
    ("Qui [[0]] una moneta [[1]] [[2]] monete [[3]], [[4]]",  # with more spaces
     "Qui {count:plural:una moneta|{} monete}, {0}"),
    ("Qui [[0]]una moneta d'oro[[1]][[2]] monete d'oro[[3]], [[4]]",
     "Qui {count:plural:una moneta d'oro|{} monete d'oro}, {0}"),
    ("[[4]], qui [[0]]una moneta[[1]][[2]] monete[[3]]", "{0}, qui {count:plural:una moneta|{} monete}"),
    ("Qui [[1]]una moneta[[0]][[2]] monete[[3]], [[4]]", None),  # the bar before the plural
    ("Qui [[2]] [[0]]una moneta[[1]]monete[[3]], [[4]]", None),  # the number out of its form
    ("Qui [[0]]una moneta[[1]][[2]] monete, [[4]][[3]]", None),  # something of the sentence inside a form
    ("Qui [[0]]una|moneta[[1]][[2]] monete[[3]], [[4]]", None),  # a form more
    ("Qui [[0]]una moneta[[1]][[2]] monete, [[4]]", None),
]


def main():
    ok = 0
    for s, expected in CASES:
        shielded, found = text.protect(s)
        put_back_text = text.restore_placeholders(shielded, found)
        outcome = found == expected and put_back_text == s
        ok += outcome
        print(("OK    " if outcome else "ERROR ") + "  %r -> %r %s" % (s, shielded, found))
    codes = text.protect(COINS)[1]
    for answer, expected in TRANSLATED:
        found = text.restore_placeholders(answer, codes)
        ok += found == expected
        print(("OK    " if found == expected else "ERROR ") + "  %r -> %r" % (answer, found))
    checks = [("a saved translation with another word in place of 'plural' is to be redone", "placeholders" in
               project.entry_problems("{0:plural:an apple|{} apples}", "{0:plurale:una mela|{} mele}", "it")),
              ("... nor is it taken from the shared memory", not project.valid_shared_entry(
                  "{0:plural:an apple|{} apples}", "{0:plurale:una mela|{} mele}", "it", {"by_hand": True})),
              ("a good one is not", not project.entry_problems(
                  "{0:plural:an apple|{} apples}", "{0:plural:una mela|{} mele}", "it"))]
    added = [text.restore_placeholders(answer, ["{w}", "{x}"], shielded) for shielded, answer in (
        ("Yes,[[0]] they were.[[1]] Madelyn", "S\u00ec,[[0]] lo erano.[[[1]] Madelyn"),
        ("[[0]] of [[1]]", "[[0]]] di [[1]]"),
        ("[ [[0]] ] [[1]]", "[[[0]]] [[1]]"), ("[[0]][[1]]", "[[0]][[1]]"))]
    checks.append(("a bracket that the translator added to a code is removed, one of the text stays (%r)" % added,
                   added == ["S\u00ec,{w} lo erano.{x} Madelyn", "{w} di {x}", "[{w}] {x}", "{w}{x}"]))
    start = time.time()
    text_ = "x"
    for _ in range(40):
        text_ = "{n,plural,one{" + text_ + "}x}"
    for hostile in (text_, "{a:" * 3300, "{n,plural,one{" * 700, "<a={0:plural:a|b}>" * 550, "|plural(" * 1250):
        text.protect(hostile)
    checks.append(("texts written badly on purpose do not stop the work", time.time() - start < 20))
    for name, outcome in checks:
        ok += outcome
        print(("OK    " if outcome else "ERROR ") + "  " + name)
    total = len(CASES) + len(TRANSLATED) + len(checks)
    print("\nRESULT: %d/%d checks passed" % (ok, total))
    return ok == total


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main() else 1)
