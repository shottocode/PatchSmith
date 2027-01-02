"""Letters that the game's fonts lack, in Ren'Py games: drawn with another font (see adapter_renpy.other_font).

The games and the fonts are fake, the Windows folder too: the result does not depend on the fonts of this PC. The added
script really runs, with a stand-in for the engine's TextSegment. Covers:
- the choice of the font: the engine's own when it has the letters, otherwise one of Windows, by its real characters;
  no choice (and the refusal of always) if no font has them or the engine does not choose the font letter by letter;
- the added script: only the missing letters change font, the others and the unknown fonts stay as they are; the font of
  Windows is opened from its folder and never copied; the game's own file_open_callback still works;
- the font missing while playing: the game keeps its original texts;
- Latin languages: the replaced letters of always (e'), another font only for a letter without a replacement;
- Reapply and Restore originals; Thai may start a new line.

Usage: python -I test/test_fonts_added.py <empty-folder>
"""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_renpy as t  # noqa: E402
from patchsmith import adapter_renpy as renpy, auto as automatic, backend, ollama, project  # noqa: E402,F401
# (ollama here and not when it is needed: with the fake Windows folder Python cannot prepare its connections)

JAPANESE = "\u65e5\u672c\u8a9e\u3042\u3092\u30a2\u30f3"
RUSSIAN = "\u0420\u0443\u0441\u0441\u043a\u0438\u0439\u0451"
POLISH = "\u0142\u0105"  # the first has no replacement, the second becomes "a"
THAI = "\u0e20\u0e32\u0e29\u0e32\u0e44\u0e17\u0e22"
WORDS = {"ja": JAPANESE, "ru": RUSSIAN, "pl": POLISH, "it": "\u00e8", "th": THAI}


class Segment:
    """The engine's TextSegment, as far as the font is concerned."""

    def __init__(self, source=None, font="fonts/Story.ttf"):
        self.font, self.size = (source.font, source.size) if source else (font, 22)

    def subsegment(self, text):
        yield self, text


def windows(base, **fonts):
    """A fake Windows folder with these fonts {name: characters}."""
    for name, chars in fonts.items():
        t.write(base, "Fonts/" + name.replace("_", "."), t.ttf(chars))
    os.makedirs(os.path.join(base, "Fonts"), exist_ok=True)
    os.environ["SystemRoot"] = base


def game(folder, engine=True, own_font=False, kind="rpyc", **k):
    t.game(folder, kind, **dict({"font": t.LETTERS}, **k))
    if engine:
        t.write(folder, "renpy/text/text.py",
                "class TextSegment(object):\n    def subsegment(self, s):\n        pass\n")
        t.write(folder, "renpy/loader.py", "if renpy.config.file_open_callback:\n    pass\n")
    if own_font:
        t.write(folder, "renpy/common/DejaVuSans.woff2", b"wOF2")  # as from 8.5 on: Python can't read it
    return folder


def play(folder, language, kind=Segment, **options):
    """(the game being played, the class the script changed)."""
    module = types.ModuleType("renpy.text.text")
    module.TextSegment = kind = type("TextSegment", (kind,), {"subsegment": kind.subsegment})
    sys.modules["renpy.text.text"] = module
    try:
        return t.Playing(folder, language, **dict({"file_open_callback": None}, **options)), kind
    finally:
        del sys.modules["renpy.text.text"]


def pieces(kind, text, font="fonts/Story.ttf"):
    return [(s.font, p) for s, p in kind(font=font).subsegment(text)]


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    before = os.environ.get("SystemRoot"), backend.Fake.translate_lines
    # the test translator, with letters of the language
    backend.Fake.translate_lines = lambda self, lines, origin, dest: [
        "[%s] %s %s" % (dest, WORDS[dest], line) for line in lines]
    try:
        run(base)
    finally:
        os.environ["SystemRoot"], backend.Fake.translate_lines = before[0] or "", before[1]
    passed = sum(ok for _, ok in t.OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(t.OUTCOMES)))
    return passed == len(t.OUTCOMES)


def run(base):
    check = t.check
    full = os.path.join(base, "Windows")
    windows(full, YuGothM_ttc=t.LETTERS + "\u65e5", LeelawUI_ttf=THAI,
            msgothic_ttc=t.LETTERS + JAPANESE + "\u306f\u3044\u3048")  # (also those of "Yes" and "No")

    # --- a font of Windows
    folder = game(os.path.join(base, "Japanese"))
    start = t.fingerprints(folder)
    _path, completed, outcome, lines = t.translate(folder, "ja")
    added = sorted(set(t.fingerprints(folder)) - set(start))
    check("Japanese with a font of Windows: translated, and the font chosen is the one that has the letters",
          completed and outcome.code == "OK" and any("msgothic.ttc" in r for r in lines))
    check("only scripts and the manifest are added: no font is copied, no file of the game changes",
          [os.path.basename(n) for n in added] == ["patchsmith", "patchsmith_start.rpy", "patchsmith_texts_01.rpy",
                                                   renpy.MANIFEST]
          and {n: h for n, h in t.fingerprints(folder).items() if n in start} == start)
    opened = []
    played, kind = play(folder, "ja", file_open_callback=lambda name: opened.append(name))
    check("the texts are shown in Japanese", JAPANESE in played.show(t.NIGHT))
    font = "patchsmith_font.ttc"
    check("only the missing letters change font: Latin letters, numbers and spaces stay in the game's font",
          pieces(kind, "Go 10% " + JAPANESE + " ok") == [("fonts/Story.ttf", "Go 10% "), (font, JAPANESE + " "),
                                                          ("fonts/Story.ttf", "ok")]
          and pieces(kind, "Hello") == [("fonts/Story.ttf", "Hello")] and pieces(kind, "") == [("fonts/Story.ttf", "")])
    check("the font is recognized however the game calls it; an unknown one is left alone",
          pieces(kind, "\u65e5", "0@Fonts/STORY.ttf") == [(font, "\u65e5")] == pieces(kind, "\u65e5", "story.ttf")
          and pieces(kind, "\u65e5", "icons.png") == [("icons.png", "\u65e5")]
          and pieces(kind, "\u65e5", None) == [(None, "\u65e5")])
    with played.config.file_open_callback("fonts/" + font) as f, \
            open(os.path.join(full, "Fonts", "msgothic.ttc"), "rb") as real:
        same = f.read() == real.read()
    check("the engine gets the font from the Windows folder, and the game's own callback still answers for the rest",
          same and played.config.file_open_callback("images/a.png") is None and opened == ["images/a.png"])
    _again, twice = play(folder, "ja", kind)  # as when the engine reloads the game without closing
    check("a script that runs twice does not divide the texts twice",
          vars(twice)["patchsmith_before"] is not vars(twice)["subsegment"]
          and pieces(twice, "a\u65e5") == [("fonts/Story.ttf", "a"), (font, "\u65e5")])
    windows(os.path.join(base, "Other PC"))
    played, kind = play(folder, "ja")
    check("on a PC without that font the game keeps its original texts and fonts",
          played.show(t.NIGHT) == t.NIGHT and played.config.file_open_callback is None
          and pieces(kind, "\u65e5") == [("fonts/Story.ttf", "\u65e5")])
    played = t.Playing(folder, "ja")
    check("with an engine of another shape too", played.show(t.NIGHT) == t.NIGHT)
    windows(full)
    written = t.fingerprints(folder)
    renpy.uninstall(folder, lambda _m: None)
    gone = t.fingerprints(folder) == start
    check("Reapply writes the same scripts again; Restore originals leaves the game as it was",
          gone and automatic.reapply(folder, lambda _m: None, test=True)
          and {n: h for n, h in t.fingerprints(folder).items() if n.endswith(".rpy")}
          == {n: h for n, h in written.items() if n.endswith(".rpy")}
          and (automatic.restore(folder, lambda _m: None), t.fingerprints(folder) == start)[1])

    # --- the engine's own font
    folder = game(os.path.join(base, "Russian"), own_font=True, kind="rpa")
    _path, completed, outcome, lines = t.translate(folder, "ru")
    played, kind = play(folder, "ru")
    check("Russian: the engine's own font is enough, Windows is not needed (fonts of the game inside an archive)",
          completed and any("DejaVuSans.ttf" in r for r in lines) and played.config.file_open_callback is None
          and RUSSIAN in played.show(t.NIGHT)
          and pieces(kind, "A " + RUSSIAN) == [("fonts/Story.ttf", "A "), ("DejaVuSans.ttf", RUSSIAN)])

    # --- nothing to do it with
    def refused(name, **k):
        folder = game(os.path.join(base, name), **k)
        start = t.fingerprints(folder)
        _path, _completed, outcome, _ = t.translate(folder, "ja")
        return outcome.code == "NOT_SUPPORTED" and "fonts" in outcome.reason and t.fingerprints(folder) == start

    check("an engine that does not choose the font letter by letter: refused as before, nothing written",
          refused("Old engine", engine=False))
    windows(os.path.join(base, "Other PC"))
    check("no font of the PC has the letters: refused as before, nothing written", refused("No font", own_font=True))
    windows(full)

    # --- Latin languages
    folder = game(os.path.join(base, "Italian"), own_font=True)
    completed, script = t.translate(folder)[1], os.path.join(folder, "game", "patchsmith", "patchsmith_start.rpy")
    with open(script, encoding="utf-8") as f:
        text = f.read()
    check("Italian keeps the replaced letters (e') and the start script of always", completed
          and "e' " + t.NIGHT in t.Playing(folder).show(t.NIGHT) and "font" not in text)
    folder = game(os.path.join(base, "Polish"), own_font=True)
    completed = t.translate(folder, "pl")[1]
    played, kind = play(folder, "pl")
    check("Polish: a letter without a replacement brings the other font, then all its letters are the real ones",
          completed and POLISH in played.show(t.NIGHT)
          and pieces(kind, "a" + POLISH) == [("fonts/Story.ttf", "a"), ("DejaVuSans.ttf", POLISH)])
    folder = game(os.path.join(base, "Polish, all letters"), own_font=True, font=t.LETTERS + POLISH)
    t.translate(folder, "pl")
    with open(os.path.join(folder, "game", "patchsmith", "patchsmith_start.rpy"), encoding="utf-8") as f:
        check("a game whose font has the letters gets no other font", "other_font" not in f.read())

    # --- Thai
    folder = game(os.path.join(base, "Thai"))
    completed = t.translate(folder, "th")[1]
    played, kind = play(folder, "th")
    shown = played.show(t.NIGHT)
    check("Thai, written without spaces: a new line may start before a syllable",
          completed and "\u0e29\u0e32\u200b\u0e44\u0e17\u0e22" in shown
          and [f for f, _ in pieces(kind, "\u0e32\u200b\u0e44")] == [font])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
