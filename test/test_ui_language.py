"""Interface language (ui_language.py, patchsmith/ui_language/*.json).

Usage: python -I test/test_ui_language.py <test_folder_that_does_not_exist>
- translation of the texts: identical, with values inside (%s, %d), translated pieces inside, log prefixes, several
  lines;
- the files of the languages: every program text is there, with the same placeholders in the same order and the names
  of the buttons as they are on the buttons; texts already in another language stay as they were and the code is not
  there;
- command line: English commands and Italian aliases are the same; help (-h) in the interface language;
- the window in English: buttons, drop-down menus, "From"/"To" languages (and back to the code), little flag with the
  languages menu; once a language is chosen, the whole window (log included) changes at once, without reopening, and
  remembers it.
"""
import json
import os
import re
import subprocess
import sys
import time
import tkinter as tk
from tkinter import font as tkfont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

from patchsmith import (gui, icon, ui_language as ui, language,  # noqa: E402
                        project)
from patchsmith.text import readable  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def test_translation():
    ui.set_("it")
    t = ui.translate
    check("identical texts, with values inside, pieces inside, log prefixes, fallbacks and lines not in the file",
              t("Create report") == "Crea rapporto"
              and t("Translated 400 of 1654 (24%)...") == "Tradotti 400 di 1654 (24%)..."
              and t("  ! The game is open: close it and try again.") == "  ! Il gioco è aperto: chiudilo e riprova."
              and t("Analysis and translation: D:\\games\\x") == "Analisi e traduzione: D:\\games\\x"
              and t("English (en)") == "Inglese (en)"
              and t("A sentence that is not in the file") == "A sentence that is not in the file"
              and t("Create report\nCreate report") == "Crea rapporto\nCrea rapporto")
    check("operation in progress under the log: its name with the dots after it (… or ...) translated, the dots kept",
              t("Analysis and translation…") == "Analisi e traduzione…" and t("Reapply...") == "Riapplica..."
              and t("A sentence that is not in the file…") == "A sentence that is not in the file…")
    # a message made of several entries of the file one after the other (also an entry of two sentences): in groups
    # of sentences
    entries = ui._state["texts"]
    test = {"%s are missing. I'll add them.": "Mancano %s. Le metto io.",
            "%d sentences are left.": "%d frasi sono rimaste."}
    entries.update(test)
    ui._state["models"] = None
    try:
        check("message of several sentences: translated in groups of sentences, those not in the file stay",
                  t("à, è are missing. I'll add them. 3 sentences are left.")
                  == "Mancano à, è. Le metto io. 3 frasi sono rimaste."
                  and t("The game is open: close it and try again. A new sentence.")
                  == "Il gioco è aperto: chiudilo e riprova. A new sentence.")
    finally:
        for k in test:
            del entries[k]
        ui._state["models"] = None
    # the "not supported" window: the reason goes after a colon with a lowercase initial, and the paragraph after it
    # must not end up inside it (with Oodle's and the consoles' reasons, of two sentences, both stayed in English)
    from patchsmith import adapter_unreal, archive, auto as automatic, outcome
    from patchsmith import adapter_unity
    too_new = "its IL2CPP metadata is version 107 (Unity 6000.5.5f1), BepInEx 6 reads versions 23-106 for now"
    reasons = [adapter_unreal.REASON_OODLE % "D:\\PatchSmith\\components\\oodle", automatic.REASON_CONSOLE % "Xbox",
               automatic.REASON_CRC, automatic.REASON_IL2CPP, automatic.REASON_ENCRYPTED % "GemShell",
               adapter_unity.REASON_BEPINEX6 % (too_new, adapter_unity.RESTORE_BEPINEX6),
               adapter_unity.REASON_BEPINEX6 % (too_new, ""), automatic.REASON_TYRANO,
               archive.REASON_UNREADABLE % "app.asar", archive.REASON_CHECKED % "app.asar",
               archive.REASON_SIGNED % "Game.exe", archive.REASON_ENCRYPTED % "package.nw",
               automatic.REASON_GODOT_ENCRYPTED, automatic.REASON_GODOT_NO_TEXTS, automatic.REASON_GODOT_OVERRIDE,
               automatic.REASON_GODOT_UNREADABLE % "it was made with Godot 2, and PatchSmith only reads Godot 3 and 4"]
    untranslated = []
    for reason in reasons:
        text = t(outcome.window(outcome.Outcome("NOT_SUPPORTED", reason, actions=["create_report"]))["text"])
        translated_reason = t(reason)
        expected = ui._uncapitalized(translated_reason)  # ('BepInEx' keeps its capital)
        if expected not in text or "I haven't made" in text or reason[:30].lower() in text.lower():
            untranslated.append(reason[:40])
    check("'not supported' window: the reason after the colon (lowercase) and the paragraph after it translated, "
          "also for reasons of several sentences (%s)" % untranslated[:2], not untranslated)
    text = "I couldn't recognize the game's engine and found no files with texts to translate."
    text = outcome.window(outcome.Outcome("NOT_SUPPORTED", text, actions=["create_report"]))["text"]
    check("'not supported' window: the English \"I\" after the colon keeps its capital, in Italian it does not",
          "translated: I couldn't recognize" in text and "tradurre: non ho riconosciuto" in t(text))
    partial = [outcome.window(outcome.Outcome("PARTIAL", automatic._left_in_note(where), written=True,
                                              translated_items=12, extra={"left_in": where}), "translate")["text"]
               for where in ("app.asar", ".ks")]
    check("'partially installed' window of a game with texts out of reach: every paragraph translated",
              all("Solo una parte del gioco è tradotta" in x for x in map(t, partial))
              and "Sono tradotti solo i testi nei file accanto a app.asar: quelli" in t(partial[0])
              and "la storia resta nella lingua originale" in t(partial[1])
              and t("Partly done. " + automatic._left_in_note(".ks")).startswith("Fatto in parte. Sono tradotti"))
    ui.set_("en")
    check("in English (the code's language) no translation", ui.translate("Create report") == "Create report")
    languages = ui.languages()
    names = {code: info["name"] for code, info in languages.items()}
    check("available languages: English (from the code) and those of the files (%s)" % ", ".join(names.values()),
          names == {"en": "English", "it": "Italiano", "es": "Español", "pt": "Português (Brasil)", "ru": "Русский",
                    "de": "Deutsch", "fr": "Français"} and all(info["flag"] for info in languages.values()))
    ui.set_("de")
    capital = ui.translate(outcome.window(outcome.Outcome("NOT_SUPPORTED", automatic.REASON_CRC,
                                                          actions=["create_report"]))["text"])
    check("German: a reason after a colon keeps its capital letter (its first word can be a noun)",
          ui.translate(automatic.REASON_CRC) in capital)
    ui.set_("en")
    # first start: the Windows language if PatchSmith has it, otherwise English; the chosen one is saved
    real, before = language.windows_language, os.environ.pop("PATCHSMITH_INTERFACE", None)
    try:
        defaults = {}
        for windows in ("it-IT", "en-US", "fr-CA", "de-DE", "pt-PT", "ja-JP", None):
            language.windows_language = lambda default_language="it", w=windows: w
            defaults[windows] = ui.default_language()
    finally:
        language.windows_language = real
        if before is not None:
            os.environ["PATCHSMITH_INTERFACE"] = before
    check("language at first start: the Windows one if available, otherwise English (%s)" % defaults,
              defaults == {"it-IT": "it", "en-US": "en", "fr-CA": "fr", "de-DE": "de", "pt-PT": "pt", "ja-JP": "en",
                           None: "en"})


def _in_order(text):
    """{kind of placeholder: those of the text, in order}: the values are put back by kind, one after the other."""
    output = {}
    for m in ui._MARKER.findall(text):
        output.setdefault(m[-1], []).append(m)
    return output


def _renamed_buttons(texts):
    """Sentences that quote a text of the window ('Reapply') and whose translation calls it in another way."""
    quoted = re.compile(r"""(?<!\w)(['"])([A-Z][^'"%]{3,40}?)(?:…|\.\.\.)?\1(?!\w)""")
    output = []
    for k, v in texts.items():
        for _q, name in quoted.findall(k):
            label = texts.get(name) or texts.get(name + "…")
            if label and k not in (name, name + "…") and label.rstrip("….").lower() not in v.lower():
                output.append((name, v[:60]))
    return output


def test_files():
    needed = list(ui.program_texts())
    for code in sorted(set(ui.languages()) - {ui.SOURCE}):
        _test_file(code, needed)
    check("program texts: no code or word lists",
              not ui._looks_like_text("if not _done:") and not ui._looks_like_text("if f == null:")
              and not ui._looks_like_text(" ".join(sorted(language._WORDS["en"])))
              and not any(map(ui._looks_like_text, ("second[oaie]", "segund[oa]s?", "sixièmes?", "erste[nrsm]?")))
              and ui._looks_like_text("Continue?") and ui._looks_like_text("[Test] Continue?")
              and ui._looks_like_text("The game is open: close it and try again.")
              and ui._looks_like_text("Game texts: %d, already translated: %d%s, to translate: %d"))


def _test_file(code, needed):
    with open(os.path.join(ui.FOLDER, code + ".json"), encoding="utf-8") as f:
        texts = json.load(f)["texts"]
    mismatched = [k for k, v in texts.items() if _in_order(k) != _in_order(v)]
    check("%s: %d texts, every translation with the same placeholders, in the same order (%s)"
          % (code, len(texts), mismatched[:3]), len(texts) > 1000 and not mismatched)
    edges = [k for k, v in texts.items() if not v.strip() or k.count("\n") != v.count("\n")
             or k[:len(k) - len(k.lstrip())] != v[:len(v) - len(v.lstrip())]
             or k[len(k.rstrip()):] != v[len(v.rstrip()):]]
    check("%s: no empty translations, the same spaces at the start and at the end, the same lines (%s)"
          % (code, edges[:3]), not edges)
    renamed = _renamed_buttons(texts)
    check("%s: the buttons quoted in a sentence are called as on the button (%s)" % (code, renamed[:3]), not renamed)
    if code == "it":
        plain = [v for v in texts.values() if readable(v) != v]
        check("it: accents, not apostrophes (%s)" % plain[:2], not plain)
    # the code's texts that are not English (markers written into games, words to recognize the languages) stay as
    # they are, and the code (e.g. the script for Godot) is not among the texts to translate
    changed_files = [k for k, v in texts.items() if language.obvious_language(k.replace("e.g.", ""), "en")
                     and v != k]
    code_inside = [k for k in texts if k.startswith("if ") or "==" in k or k.startswith("the and of ")]
    check("%s: texts in other languages left as they were (%s), no code (%s)"
          % (code, changed_files[:2], code_inside[:2]), not changed_files and not code_inside)
    missing = [k for k in needed if k not in texts]
    check("%s: every program text is there (%d missing: %s)" % (code, len(missing), missing[:2]), not missing)


# messages that the program puts together from more pieces, as they are when they reach the window or the log
COMPOSED = (
    "Installing the local translator: stopped. 'Install…' resumes the download where it left off.",
    "Analysis and translation: stopped. The translations done are saved: 'Analyze and translate' resumes from there.",
    "Analysis and translation: translator not ready yet.", "No rows with this search",
    "You have 1 unsaved correction. Save the corrections and write them into the game?",
    "You have 3 unsaved changes: save the corrections before continuing?",
    "Your manual corrections (2) stay as they are. 5 translations are from an old version of PatchSmith, which didn't "
    "remember which ones you fixed by hand: I'll re-translate them too. If a new translation fails, the previous one "
    "stays. Estimated time: 5 minutes (the game must stay closed). Then I write them into the game.",
    "On the game's disk (D:) only 1.2 GB is free: PatchSmith saves a copy of the original files and adds its own files"
    ". With a full disk the operation would stop halfway: free up some space and try again, or continue anyway.",
    '12 phrases translated and written to the game (3 temporary lines replaced); 4 still untranslated ("Analyze and '
    'translate" retries them with new parameters). The game is open: close it and try again.',
    "7 written to the game, one left as it was (the line had been changed after the fix)",
    "  -> not done: the game is open.", "Problems fixed: 1, to do: 2, to fix with the game closed or without "
    "read-only: 3.", "  5 of 9 texts translated; 2 adapted to the font characters; 1 left untranslated (characters "
    "that can't be drawn)",
    "New phrases while playing: XUnity requests them from Google on its own, without PatchSmith's pauses, but Google "
    "is paused (blocked) until 18:30 on 22/10: they stay untranslated. I'm turning off the translator, as you "
    "requested.",
    "[to do] The game is open: close it and try again.",
    "    already tried to fix it on 22/10 at 18:30 (3 files), but the problem is still there",
    "Google is paused and resumes at 18:30 tomorrow (block received at 18:30): PatchSmith won't send requests before "
    "then, so as not to extend it.",
    "Steam: Italian (it) is one of the official languages",
    'Steam recognizes this game ("Forager", launched by Forager.exe): Italian (it) is not one of the official '
    "languages",
    "I can't find the game settings yet: start it once and close it, then repeat 'Analyze and translate' and I'll try "
    "to set Italian (it) myself (or choose Italian (it) in the game's options menu).",
)


def test_composed():
    """Nothing stays in English in the messages made of more pieces."""
    before = ui.current()
    try:
        for code in sorted(set(ui.languages()) - {ui.SOURCE}):
            ui.set_(code)
            left = []
            for text in COMPOSED:
                shown = ui.translate(text)
                same = [pair for pair in re.findall(r"(?=(?<![\w'])([a-z']+ [a-z']+)\b)", text) if pair in shown]
                if same or shown == text:
                    left.append((shown, same))
            check("%s: nothing stays in English in the messages made of more pieces (%s)" % (code, left[:3]), not left)
    finally:
        ui.set_(before)


def _pixel_png(path):
    """The RGBA pixel rows of a PNG written by icon.png (without filters), to compare the pixels and not the
    compressed bytes: zlib and zlib-ng (Python 3.14+) compress differently."""
    import struct
    import zlib
    with open(path, "rb") as f:
        data = f.read()
    side, position, compressed = struct.unpack(">I", data[16:20])[0], 8, b""
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        if kind == b"IDAT":
            compressed += data[position + 8:position + 8 + length]
        position += 12 + length
    raw = zlib.decompress(compressed)
    line = 1 + 4 * side
    return [raw[i * line + 1:(i + 1) * line] for i in range(side)]


def test_sounds(app, root):
    """Sounds: off by default, the button turns them on (and remembers it); at the end of an operation the first dialog
    plays the sound of its type only once; the check at startup does not; all of them sounds.DURATION seconds long."""
    import wave
    import io
    from patchsmith import sounds, theme
    heard, real = [], sounds.play
    sounds.play = heard.append
    try:
        sounds_off = not app.sounds_on
        app._change_sounds()
        with open(gui._settings(), encoding="utf-8") as f:
            saved_sounds = json.load(f).get("sounds")
        is_on = heard == ["click"]
        del heard[:]

        def fake_operation(*_a):  # like _finish_operation: two dialogs one after the other
            theme.ON_SHOW("error")
            theme.ON_SHOW("info")
        real_finish = app._finish_operation
        app._finish_operation = fake_operation
        app._finish("Analysis and translation", None, None)
        after_error = list(heard)
        app._finish_operation = lambda *_a: theme.ON_SHOW("question")
        app._finish("Analysis and translation", None, None)
        app._finish_operation = lambda *_a: theme.ON_SHOW("warning")  # a warning: like a question
        app._finish("Analysis and translation", None, None)

        def partly(*_a):  # partly translated (warning), as in _show_window: "done"
            app._forced_sound = "done"
            theme.ON_SHOW("warning")
        app._finish_operation = partly
        app._finish("Analysis and translation", None, None)
        app._operation, app._auto_check = "check", True
        app._finish("Check", None, None)  # at startup no "done" (even partly translated): the warning plays
        app._operation, app._auto_check = None, False
        app._finish_operation = real_finish
        theme.ON_SHOW("info")  # outside the end of an operation every dialog plays: information and warnings
        theme.ON_SHOW("warning")  # like questions (e.g. the Google warning when you choose it), errors as errors
        theme.ON_SHOW("error")
        root.after(150, lambda: [w.destroy() for w in root.winfo_children() if isinstance(w, tk.Toplevel)])
        app._sound_pending = True
        theme.inform(root, app.colors, "Test", "A real window: calls ON_SHOW")
        # the buttons' click: a pressed one plays, a disabled one does not (also in another window)
        events = list(heard)
        del heard[:]
        another = tk.Toplevel(root)
        button, off_button = gui.ttk.Button(another, text="Test"), gui.ttk.Button(another, text="Off")
        button.pack()
        off_button.pack()
        off_button.state(["disabled"])
        root.update()
        button.event_generate("<ButtonPress-1>", x=5, y=5)
        off_button.event_generate("<ButtonPress-1>", x=5, y=5)
        button_clicks = list(heard)
        another.destroy()
        app._change_sounds()  # off again
        mute_button = gui.ttk.Button(root, text="Mute")
        mute_button.place(x=0, y=0)
        root.update()
        del heard[:]
        mute_button.event_generate("<ButtonPress-1>", x=5, y=5)  # sounds off: nothing
        button_clicks.append(list(heard))
        mute_button.destroy()
        with open(gui._settings(), encoding="utf-8") as f:
            sounds_off_after = json.load(f).get("sounds") is False and not app.sounds_on
    finally:
        sounds.play = real
    durations = [wave.open(io.BytesIO(sounds.SOUNDS[n]())).getnframes() / sounds.SAMPLE_RATE
                 for n in ("done", "error", "question")]
    click = wave.open(io.BytesIO(sounds.click())).getnframes() / sounds.SAMPLE_RATE
    check("sounds: off by default, turned on (with the click) and remembered by the button; at the end of an operation "
              "the first window plays \"done\" if it is information or a partial translation (not at the check "
              "at startup); every other window always, errors as errors and the rest as questions (%s); duration %s"
              % (events, durations),
              sounds_off and saved_sounds is True and is_on and after_error == ["error", "question"]
              and events == ["error", "question", "question", "question", "done", "question", "question", "question",
                              "error", "done"]
              and sounds_off_after
              and all(abs(d - sounds.DURATION) < 0.001 for d in durations) and click < 0.1)
    check("button clicks (also in another window), not for disabled ones nor with sounds off (%s)"
              % button_clicks, button_clicks == ["click", []])


def test_music(app):
    """Background music: off by default, the button with the note turns it on and off (and remembers it); Windows does
    the loop without gaps (tested with silence); "Mine" with exactly 16 bars."""
    import inspect
    from patchsmith import music
    calls, actual = [], (music.launch, music.stop)
    music.launch, music.stop = (lambda *_a: calls.append("start")), (lambda: calls.append("stop"))
    try:
        music_off = not app.music_on
        app._change_music()
        with open(gui._settings(), encoding="utf-8") as f:
            saved_music = json.load(f).get("music")
        app._change_music()
        with open(gui._settings(), encoding="utf-8") as f:
            music_off_after = json.load(f).get("music") is False
    finally:
        music.launch, music.stop = actual
    silent = b"\0\0" * int(0.2 * music.SAMPLE_RATE)  # 0.2 seconds of silence, repeated by the Windows loop
    modal_open = music._open(silent)
    time.sleep(0.7)
    played = music._played()
    music._close()
    # ready in advance: the first time generated and written to a file (here in a temporary test folder), then read
    # from the file in an instant
    import tempfile
    old_folder, tempfile.tempdir = tempfile.tempdir, tempfile.mkdtemp()
    try:
        music._READY.clear()
        generated = music.prepare()
        written_lang = os.path.isfile(music._ready_file("mine"))
        music._READY.clear()
        start = time.time()
        loaded = music.prepare()
        seconds = time.time() - start
    finally:
        tempfile.tempdir = old_folder
    melody = re.search(r'melody = """(.*?)"""', inspect.getsource(music.mine), re.S).group(1)
    measures = [sum(p for _n, p in music._read(b)) for b in re.split(r"\s{3,}", melody.strip())]
    check("music: off by default, turned on and off by the button with the note and remembered (%s); seamless loop "
              "(%s bytes played from a block of %d); Mine with %d bars of 8 eighths" % (calls, played,
                                                                                         len(silent), len(measures)),
              music_off and saved_music is True and music_off_after and calls == ["start", "stop"]
              and (not modal_open or played and played > 2 * len(silent)) and music._state["output"] is None
              and measures == [8] * 16)
    check("music ready in advance: generated and saved the first time, then read from the file (%.3f s)" % seconds,
              generated and written_lang and loaded == generated and seconds < 0.5)


def _cut(w, output):
    """The texts of the window that do not fit in their widget, or that go out of the window."""
    top = w.winfo_toplevel()
    for c in w.winfo_children():
        if not c.winfo_ismapped() or isinstance(c, tk.Toplevel):
            continue
        try:
            text = str(c.cget("text")).strip()
        except tk.TclError:  # (it shows no text)
            text = ""
        if text and (c.winfo_reqwidth() > c.winfo_width() + 1
                     or c.winfo_rootx() + c.winfo_width() > top.winfo_rootx() + top.winfo_width()):
            output.append(text)
        if isinstance(c, gui.ttk.Combobox):
            font = tkfont.nametofont("TkTextFont", root=c)
            room = int(c.cget("width")) * font.measure("0")
            output += [v for v in map(str, c.cget("values")) if font.measure(v) > room]
        _cut(c, output)
    return output


def test_window(base):
    project.DATA_ROOT = os.path.join(base, "data_folder")
    gui.SETTINGS = None
    os.makedirs(project.DATA_ROOT, exist_ok=True)
    with open(gui._settings(), "w", encoding="utf-8") as f:
        json.dump({"interface": "en", "from": "auto", "to": "it", "backend": "google"}, f)
    root = tk.Tk()
    try:
        app = gui.App(root)
        buttons = [str(w.cget("text")) for w in app.buttons if isinstance(w, gui.ttk.Button)]
        check("window in English: buttons (%s), translator, From/To languages and back to the code" % buttons[:4],
                  "Analyze and translate" in buttons and "Create report" in buttons
                  and app.translator.get() == "Free Google (unofficial)" and app._chosen == "google"
                  and app.src_lang.get() == "Detect automatically"
                  and app._language_code(app.src_lang.get()) == language.AUTO
                  and app._language_code("English (en)") == "en" and app._target_lang() == "it")
        root.update()
        heights = (app.btn_browse.winfo_height(), app.folder_entry.winfo_height())
        positions = (app.btn_browse.winfo_rooty(), app.folder_entry.winfo_rooty())
        check("'Browse…' as tall as the folder field and level with it (%s, %s)" % (heights, positions),
                  heights[0] == heights[1] and positions[0] == positions[1])
        equal_count = all(_pixel_png(os.path.join(icon.FOLDER, "%d.png" % side)) == icon.draw(side)
                     for side in (16, 32))
        check("icon (hammer and folder) on the window and for those opened later; the images are the ones "
                  "drawn by icon.py", len(getattr(root, "_patchsmith_icon", ())) == 6 and equal_count)
        app._languages_menu()
        entries = [str(v.cget("text")).strip() for _c, v in app._language_entries]
        modal_open = app._language_dropdown is not None
        app._languages_menu()  # again: it closes
        check("little flag with the language drop-down (%s), names in their own language; opens and closes" % entries,
                  "Italiano (it)" in entries and "English (en)" in entries and app.btn_language.cget("image")
                  and modal_open and app._language_dropdown is None)
        before = app.colors["name"]
        symbol_before = str(app.btn_theme.cget("text"))
        app._change_theme()
        after, symbol_after = app.colors["name"], str(app.btn_theme.cget("text"))
        with open(gui._settings(), encoding="utf-8") as f:
            saved_theme = json.load(f).get("theme")
        app._change_theme()
        check("sun/moon button: dark <-> light theme at once (the log too), right symbol, remembered",
                  {before, after} == {"dark", "light"} and saved_theme == after and app.colors["name"] == before
                  and symbol_before == ("☾" if before == "dark" else "☀") and symbol_after != symbol_before
                  and str(app.text.cget("background")) == app.colors["field"])
        test_sounds(app, root)
        test_music(app)
        app._log("Analysis and translation: D:\\games\\x")
        app.state.set("Translated 400 of 1654 (24%)...")
        app._drain_queue()
        log_en = app.text.get("1.0", "end").strip()
        started = []
        real = gui.subprocess.Popen
        gui.subprocess.Popen = lambda *a, **k: started.append(a[0])
        try:
            app._change_ui("it")
            root.update()
            buttons = [str(w.cget("text")) for w in app.buttons if isinstance(w, gui.ttk.Button)]
            with open(gui._settings(), encoding="utf-8") as f:
                saved = json.load(f).get("interface")
            check("Italian chosen: the whole window in Italian at once, without reopening PatchSmith (buttons %s, "
                      "translator, From/To with the same choices, log, status line) and remembered" % buttons[:2],
                      not started and root.winfo_exists() and saved == "it"
                      and "Analizza e traduci" in buttons and "Crea rapporto" in buttons
                      and app.translator.get() == "Google gratuito (non ufficiale)" and app._chosen == "google"
                      and "Google gratuito (non ufficiale)" in app.translator_choice.cget("values")
                      and app.src_lang.get() == "Rileva automaticamente"
                      and app._language_code(app.src_lang.get()) == language.AUTO
                      and app._target_lang() == "it" and app.a.get() == "Italiano (it)"
                      and log_en == "Analysis and translation: D:\\games\\x"
                      and app.text.get("1.0", "end").strip() == "Analisi e traduzione: D:\\games\\x"
                      and app.state.get() == "Tradotti 400 di 1654 (24%)...")
            app._change_ui("en")
            root.update()
            buttons = [str(w.cget("text")) for w in app.buttons if isinstance(w, gui.ttk.Button)]
            check("and English again: buttons and log redone",
                      not started and "Analyze and translate" in buttons
                      and app.src_lang.get() == "Detect automatically"
                      and app.text.get("1.0", "end").strip() == log_en
                      and app.state.get() == "Translated 400 of 1654 (24%)...")
            cut, sizes = {}, {}
            for code in ui.languages():
                app._change_ui(code)
                for service in ("google", "deepl", "mymemory", "ai", "local"):
                    app.translator.set(gui.TRANSLATORS[service])
                    app._change_translator()
                    root.update()
                    cut.update({(code, service): x for x in [_cut(root, [])[:2]] if x})
                sizes[code] = root.winfo_width()
            app._change_ui("en")
            check("in every language, with every translator, no button, label or menu entry is cut (window %s): %s"
                  % (sizes, cut), len(sizes) == len(ui.languages()) and not cut)
        finally:
            gui.subprocess.Popen = real
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
        ui.set_("it")
        gui._translate_constants()


def test_executable(base):
    """PatchSmith.exe with the icon next to a test PatchSmith.pyw: compiled, not rebuilt if already up to date, and on
    double click it opens the .pyw with the installed Python (here the test .pyw only writes a file)."""
    if not sys.platform.startswith("win"):
        return
    folder = os.path.join(base, "program with spaces")
    os.makedirs(folder)
    with open(os.path.join(folder, "PatchSmith.pyw"), "w", encoding="utf-8") as f:
        f.write("import os, sys\nopen(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'started.txt'), 'w')"
                ".write(sys.version)\n")
    created_one = icon.executable(folder)
    calls, real = [], icon.subprocess.run
    icon.subprocess.run = lambda *a, **k: calls.append(a)
    try:
        again = icon.executable(folder)
    finally:
        icon.subprocess.run = real
    exe = os.path.join(folder, "PatchSmith.exe")
    with open(exe, "rb") as f:
        data = f.read()
    started_file = os.path.join(folder, "started.txt")
    if created_one:
        subprocess.run([exe], timeout=30)
        for _ in range(40):
            if os.path.isfile(started_file):
                break
            time.sleep(0.25)
    check("PatchSmith.exe with the icon inside next to the .pyw (%d bytes); not rebuilt if up to date; opens the .pyw "
              "with Python" % len(data), created_one and again and not calls and data[:2] == b"MZ"
              and b"\x89PNG" in data and os.path.isfile(started_file))


def test_command_line(base):
    """Commands and options in English, the former Italian names as aliases; the help in the interface language."""
    smith = os.path.join(project.PROJECT_FOLDER, "smith.py")
    game = os.path.join(base, "empty game")
    os.makedirs(game)

    def run_command(arguments, window_language):
        test_env = dict(os.environ, PATCHSMITH_DATA=os.path.join(base, "data-cli"),
                        PATCHSMITH_INTERFACE=window_language)
        r = subprocess.run([sys.executable, "-I", smith] + arguments, capture_output=True, encoding="utf-8",
                           errors="replace", env=test_env, timeout=120)
        return r.returncode, r.stdout
    english, alias = run_command(["detect", game], "it"), run_command(["rileva", game], "it")
    check("command line: 'detect' and the former name 'rileva' do the same",
              english[0] == 0 and english == alias)
    code, help_text = run_command(["-h"], "en")
    _, auto_help = run_command(["auto", "-h"], "en")
    _, help_it = run_command(["-h"], "it")
    check("help in English: English commands with the aliases, translated explanations; in Italian it stays Italian",
              code == 0 and "restore (ripristina)" in help_text and "restores the original game files" in help_text
              and "--force, --forza" in auto_help and "--from LANG" in auto_help
              and "rimette i file originali del gioco" in help_it)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    test_translation()
    test_files()
    test_composed()
    test_command_line(base)
    test_window(base)
    test_executable(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
