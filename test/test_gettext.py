"""Games that keep their translations in gettext catalogues (adapter_gettext, gettext_files).

Usage: python -I test/test_gettext.py <test_folder_that_does_not_exist>
- reading and writing .po and .mo files: contexts, plurals, escapes, obsolete and unfinished messages, character sets,
  damaged files; the compiled ones are read back with Python's own gettext module, like a game would;
- plural forms of the target language;
- which catalogues are the game's (not those of GTK, Python packages or a launcher), whatever their folders look like,
  and how the new language is called (it, it_IT, italian);
- flow with the fake translator: new catalogue and the one in the place of the original language; Check after playing
  (files removed, game updated), a second Analyze and translate that only translates the new texts, Reapply, Restore
  originals with the folder identical;
- texts under keys, a translation of the game left halfway, one already complete, no catalogue in the original language;
- updates of the game before and after Restore originals, a second language, a program closed in the middle of a write.
"""
import gettext
import hashlib
import io
import json
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import adapter_gettext, auto as automatic, checks, gettext_files, project  # noqa: E402
from patchsmith.gettext_files import Catalogue, Entry  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def error(action, *arguments):
    try:
        action(*arguments)
    except ValueError as e:
        return str(e)
    return None


def write(folder, files):
    for name, data in files.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def fingerprints(folder):
    """{relative path: fingerprint} of the files, and the folders."""
    output = {}
    for d, folders, files in os.walk(folder):
        for f in files:
            with open(os.path.join(d, f), "rb") as data:
                output[os.path.relpath(os.path.join(d, f), folder)] = hashlib.sha256(data.read()).hexdigest()
        output.update((os.path.relpath(os.path.join(d, f), folder), "folder") for f in folders)
    return output


def compiled(messages, lang, charset="UTF-8", order="<", forms="nplurals=2; plural=(n != 1);"):
    """A .mo file written here, on its own. messages: {msgid or (msgid, plural): text or [forms]}, "context|msgid"."""
    head = "Project-Id-Version: Test 1\nLanguage: %s\nContent-Type: text/plain; charset=%s\nPlural-Forms: %s\n" % (
        lang, charset, forms)
    pairs = {b"": head.encode(charset)}
    for key, text in messages.items():
        one = "\0".join(key) if isinstance(key, tuple) else key.replace("|", "\x04")
        pairs[one.encode(charset)] = ("\0".join(text) if isinstance(text, list) else text).encode(charset)
    pairs, tables, body, start = sorted(pairs.items()), b"", b"", 28 + 16 * len(pairs)
    for column in (0, 1):
        for pair in pairs:
            tables += struct.pack(order + "2I", len(pair[column]), start + len(body))
            body += pair[column] + b"\0"
    return struct.pack(order + "7I", 0x950412DE, 0, len(pairs), 28, 28 + 8 * len(pairs), 0, start) + tables + body


def po(messages, lang):
    """A .po file written by hand. messages: {msgid: text}."""
    lines = ['msgid ""', 'msgstr ""', '"Language: %s\\n"' % lang, '"Content-Type: text/plain; charset=UTF-8\\n"', ""]
    for key, text in messages.items():
        lines += ["#: src/menu.c:12", "msgid " + json.dumps(key, ensure_ascii=False),
                  "msgstr " + json.dumps(text, ensure_ascii=False), ""]
    return "\n".join(lines).encode("utf-8")


def read(folder, rel):
    with open(os.path.join(folder, *rel.split("/")), "rb") as f:
        return f.read()


def python_reads(folder, rel):
    """The catalogue as a Python game reads it."""
    return gettext.GNUTranslations(io.BytesIO(read(folder, rel)))


TEXTS = {
    "New game": ("Nouvelle partie", "Neues Spiel"), "Load game": ("Charger une partie", "Spiel laden"),
    "Options": ("Options", "Optionen"), "Quit": ("Quitter", "Beenden"),
    "The compass points to the old lighthouse.": ("La boussole indique le vieux phare.",
                                                  "Der Kompass zeigt auf den alten Leuchtturm."),
    "You found %s in the chest!": ("Vous avez trouvé %s dans le coffre !", "Du hast %s in der Truhe gefunden!"),
    "The door is locked.\nFind the key first.": ("La porte est fermée.\nTrouvez d'abord la clé.",
                                                 "Die Tür ist verschlossen.\nFinde zuerst den Schlüssel."),
    "Sail to the island": ("Naviguer vers l'île", "Zur Insel segeln"),
    "Talk to the captain": ("Parler au capitaine", "Mit dem Kapitän sprechen"),
    "verb|Rest": ("Se reposer", "Ausruhen"), "English": ("Français", "Deutsch"),
    ("%d coin", "%d coins"): (["%d pièce", "%d pièces"], ["%d Münze", "%d Münzen"]),
}
MO = "locale/%s/LC_MESSAGES/compass.mo"


def compass(folder, extra=()):
    """A game with compiled catalogues in French and German and its texts, in English, as msgids; next to them those of
    a graphics library, of a Python package and of a launcher."""
    noise = compiled({"_Open": "_Ouvrir", "Print the document": "Imprimer le document"}, "fr")
    files = {"compass.exe": b"MZ" + bytes(500), "data/map.bin": bytes(range(256)) * 4,
             "locale/fr/LC_MESSAGES/gtk30.mo": noise, "share/launcher/fr.mo": noise,
             "lib/site-packages/thing/locale/fr/LC_MESSAGES/thing.mo": noise}
    for i, lang in enumerate(("fr", "de")):
        files[MO % lang] = compiled(dict({k: v[i] for k, v in TEXTS.items()}, **{t: t + " " + lang for t in extra}), lang)
    write(folder, files)


def check_formats():
    source = '''# header
msgid ""
msgstr ""
"Language: fr\\n"
"Content-Type: text/plain; charset=ISO-8859-1\\n"

#, fuzzy
#~ msgid "Gone"
#~ msgstr "Parti"

#: a.c:1
msgctxt "menu"
msgid "Start \\"now\\"\\t!"
msgstr "D\\351marrer"
" tout de suite"

#, fuzzy, c-format
msgid "Guess"
msgstr "Hasard"

msgid "%d day"
msgid_plural "%d days"
msgstr[0] "%d jour"
msgstr[1] "%d jours"

msgid "Untranslated"
msgstr ""
'''.encode("iso-8859-1")
    c = gettext_files.read(source, "fr.po")
    entries = {e.id: e for e in c.entries}
    check(".po: contexts, escapes, strings on several lines, plurals, unfinished and obsolete messages",
          list(entries) == ['Start "now"\t!', "Guess", "%d day", "Untranslated"] and c.language == "fr"
          and entries['Start "now"\t!'].context == "menu" and entries['Start "now"\t!'].strings == ["Démarrer tout de suite"]
          and entries["Guess"].fuzzy and not entries["Guess"].translated and not entries["%d day"].fuzzy
          and entries["%d day"].plural == "%d days" and entries["%d day"].strings == ["%d jour", "%d jours"]
          and not entries["Untranslated"].translated)
    messages = {k: v[0] for k, v in TEXTS.items()}
    for order, charset in (("<", "UTF-8"), (">", "ISO-8859-1")):
        c = gettext_files.read(compiled(messages, "fr", charset, order), "x.mo")
        found = {(e.context + "|" if e.context else "") + e.id: e.strings for e in c.entries}
        check(".mo, %s endian, %s: every message with its context and its plural forms" % (
            "little" if order == "<" else "big", charset),
            found == {k[0] if isinstance(k, tuple) else k: v if isinstance(v, list) else [v]
                      for k, v in messages.items()} and c.header["Language"] == "fr")
    c = Catalogue([Entry("Start", ["Démarrer\n\"vite\"\\"]), Entry("Start", ["Début"], context="noun"),
                   Entry("%d day", ["%d jour", "%d jours"], "%d days"), Entry("Empty", [""])],
                  {"Language": "fr", "Content-Type": "text/plain; charset=UTF-8",
                   "Plural-Forms": gettext_files.plural_forms("fr")})
    t = gettext.GNUTranslations(io.BytesIO(gettext_files.write(c, True)))
    check("compiled catalogue written: Python's own gettext finds the messages, the contexts and the plurals",
          t.gettext("Start") == "Démarrer\n\"vite\"\\" and t.pgettext("noun", "Start") == "Début"
          and t.gettext("Empty") == "Empty" and [t.ngettext("%d day", "%d days", n) for n in (0, 1, 2)] ==
          ["%d jour", "%d jour", "%d jours"])
    again = gettext_files.read(gettext_files.write(c, False), "x.po")
    check("text catalogue written: the same messages when it is read back",
          [(e.key, e.plural, e.strings) for e in again.entries] ==
          [(e.key, e.plural, e.strings) for e in c.entries if e.translated])
    data = compiled(messages, "fr")
    check("damaged or foreign files: a reason, no crash", all(
        isinstance(error(gettext_files.read, d, n), str) for d, n in (
            (data[:200], "x.mo"), (data[:20], "x.mo"), (b"", "x.mo"), (b"\0" * 100, "x.mo"),
            (b"msgid \"a\"\nfoo\n", "x.po"), (b"", "x.po"),
            (b'msgid ""\nmsgstr "charset=UTF-8\\n"\nmsgid "a"\nmsgstr "\xe9"\n', "x.po"))))


def check_plurals():
    def strings(lang, one="%d file", more="%d files"):
        return gettext_files.plural_strings(one, more, lang)
    check("plural forms: as many as the target language has, the singular only where it can be",
          strings("it") == ["%d file", "%d files"] and strings("ja") == ["%d files"]
          and strings("ru") == ["%d file", "%d files", "%d files"] and len(strings("ar")) == 6
          and strings("ru", "One file") == ["%d files"] * 3 and strings("pl", "One file")[0] == "One file"
          and strings("fr", "One file") == ["%d files", "%d files"])
    check("plural forms: every language of PatchSmith has a rule that Python can read",
          all(gettext_files._forms(gettext_files.plural_forms(c)) for c in automatic.language.NAMES))


def check_names(base):
    pattern = adapter_gettext._pattern
    check("where the language is in the path", [pattern(p) for p in (
        "locale/pt_BR/LC_MESSAGES/game.mo", "po/fr.po", "lang/zh_Hans/menu.po", "i18n/game.de.po", "i18n/game_pt_BR.po",
        "lang/fr/fr.po", "data/french/ui.mo", "readme.po", "data/main_menu.po")] == [
            ("locale/{L}/LC_MESSAGES/game.mo", "pt_BR"), ("po/{L}.po", "fr"), ("lang/{L}/menu.po", "zh_Hans"),
            ("i18n/game.{L}.po", "de"), ("i18n/game_{L}.po", "pt_BR"), ("lang/{L}/{L}.po", "fr"),
            ("data/{L}/ui.mo", "french"), None, None])
    names = {}
    for case, (codes, target) in {
            "short": (["de", "fr"], "it"), "with region": (["de_DE", "fr_FR"], "it"), "dash": (["de-DE", "fr-FR"], "ja"),
            "lower case": (["de_de", "fr_fr"], "it"), "mixed": (["de", "pt_BR"], "it"), "region": (["de", "fr"], "pt-BR"),
            "names": (["german", "french"], "it"), "three letters": (["deu", "fra"], "it"),
            "upper case": (["DE", "FR"], "it")}.items():
        folder = os.path.join(base, "names " + case)
        write(folder, {"lang/%s/ui.po" % c: po({"New game": "x " + c}, c) for c in codes})
        groups = adapter_gettext.find_groups(folder)
        names[case] = adapter_gettext.new_code(groups[0], target) if len(groups) == 1 else None
    check("the new language is written like the others of the game", names == {
        "short": "it", "with region": "it_IT", "dash": "ja-JP", "lower case": "it_it", "mixed": "it", "region": "pt_BR",
        "names": "italian", "three letters": "ita", "upper case": "IT"})
    if names["short"] != "it" or len(set(names.values())) < 5:
        print("       ", names)
    check("msgids that are keys are told from texts",
          adapter_gettext.are_keys(["menu.start", "menu.quit", "DIALOG_01", "introText"])
          and not adapter_gettext.are_keys(["Start", "Quit", "Load game", "OK"]))


def check_flow(base):
    lines = []
    folder = os.path.join(base, "Compass")
    compass(folder)
    before = fingerprints(folder)
    groups = adapter_gettext.find_groups(folder)
    check("only the game's catalogues: not those of GTK, of a Python package, of the launcher",
          [g.pattern for g in groups] == ["locale/{L}/LC_MESSAGES/compass.mo"] and groups[0].languages() == ["de", "fr"])
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    profile = project.legacy.load(open(path, encoding="utf-8")) if path else {}
    after = fingerprints(folder)
    e = outcome["outcome"]
    check("translated: a new Italian catalogue and one in the place of English, the others untouched",
          completed and e.code == "OK" and profile.get("engine") == "gettext" and e.extra.get("new_catalogue")
          and os.path.exists(os.path.join(folder, *(MO % "it").split("/")))
          and read(folder, MO % "it") == read(folder, MO % "en") and all(after.get(k) == v for k, v in before.items()))
    t = python_reads(folder, MO % "it")
    check("the game finds the translations, the contexts, the plurals and the name of the new language",
          t.gettext("New game") == "Nuova partita" and t.pgettext("verb", "Rest") == "[it] Rest"
          and "%s" in t.gettext("You found %s in the chest!") and t.ngettext("%d coin", "%d coins", 1) == "[it] %d coin"
          and t.ngettext("%d coin", "%d coins", 5) == "[it] %d coins" and t.gettext("English") == "Italiano"
          and t.info()["language"] == "it")
    from patchsmith import outcome as outcomes
    text = outcomes.window(e)["text"]
    check("the window says which language to choose in the game", "Italiano" in text and "English (en)" in text)

    check("Check after playing: nothing to report", checks.check(path, apply=False, log=None, events=[]) == [])
    os.remove(os.path.join(folder, *(MO % "it").split("/")))
    problems = checks.check(path, apply=False, log=None, events=[])
    check("Check after playing: the catalogue is gone", [p.code for p in problems] == ["TRANSLATION_REMOVED"])
    result = {}
    automatic.reapply(folder, lines.append, test=True, outcome=result)
    check("Reapply puts it back", result["outcome"].code == "OK" and fingerprints(folder)[
        os.path.join(*(MO % "it").split("/"))] == after[os.path.join(*(MO % "it").split("/"))])

    new = ["A storm is coming from the north."]
    compass(folder, new)
    updated = dict(before, **{k: v for k, v in fingerprints(folder).items() if k in before})
    problems = checks.check(path, apply=False, log=None, events=[])
    check("Check after playing: the game was updated", [p.code for p in problems] == ["UPDATED"])
    lines.clear()
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    count = next((r for r in lines if r.startswith("Game texts:")), "")
    check("after an update only the new texts are translated, and the catalogues have them (%s)" % count,
          completed and "to translate: 1" in count
          and python_reads(folder, MO % "it").gettext(new[0]) == "[it] " + new[0])
    automatic.restore(folder, lines.append, outcome={})
    check("Restore originals: the folder is identical, without the new folders", fingerprints(folder) == updated)
    result = {}
    automatic.restore(folder, lines.append, outcome=result)
    check("Restore originals again: already original", result["outcome"].code == "ALREADY_ORIGINAL")


def check_keys(base):
    """Texts under keys, .po files, a catalogue in English that is replaced."""
    lines = []
    folder = os.path.join(base, "Keys")
    english = {"menu.item%d" % i: "Go to the room number %d" % i for i in range(12)}
    english["menu.lang"] = "English"
    french = {k: v.replace("Go to the room number", "Aller dans la salle") for k, v in english.items()}
    spanish = {k: v.replace("Go to the room number", "Ir a la sala") for k, v in english.items()}
    french["menu.lang"], spanish["menu.lang"] = "Français", "Español"
    rel = "data/lang/%s/ui.po"
    write(folder, {"keys.exe": b"MZ" + bytes(300), rel % "en_US": po(english, "en_US"), rel % "fr_FR": po(french, "fr_FR"),
                   rel % "es_ES": po(spanish, "es_ES")})
    before = fingerprints(folder)
    path, completed, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    now = {c: {e.id: e.strings[0] for e in gettext_files.read(read(folder, rel % c)).entries} for c in ("it_IT", "en_US")}
    check("texts under keys: translated from the English catalogue, which is replaced with a backup",
          completed and now["it_IT"] == now["en_US"] and now["en_US"]["menu.item3"] == "[it] Go to the room number 3"
          and now["en_US"]["menu.lang"] == "Italiano"
          and os.path.exists(os.path.join(folder, *(rel % "en_US").split("/")) + project.BACKUP_SUFFIX))
    write(folder, {rel % "en_US": po(english, "en_US")})  # (a check of the files by Steam)
    problems = checks.check(path, apply=False, log=None, events=[])
    check("Check after playing: the game put its English catalogue back",
          [p.code for p in problems] == ["TRANSLATION_REMOVED"])
    path, completed, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    english["menu.new"] = "Open the last window"
    write(folder, {rel % "en_US": po(english, "en_US")})
    updated = dict(before, **{os.path.join(*(rel % "en_US").split("/")): hashlib.sha256(
        po(english, "en_US")).hexdigest()})
    problems = checks.check(path, apply=False, log=None, events=[])
    path, completed, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    now = {e.id: e.strings[0] for e in gettext_files.read(read(folder, rel % "en_US")).entries}
    check("an update of the replaced catalogue: noticed, it becomes the new original, its new texts are translated",
          [p.code for p in problems] == ["UPDATED"] and now.get("menu.new") == "[it] Open the last window")
    # a translation corrected by hand in the game's file must not become the "original"
    target = os.path.join(folder, *(rel % "en_US").split("/"))
    with open(target, "ab") as f:
        f.write(b"\n# corrected by hand\n")
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    automatic.restore(folder, lines.append, outcome={})
    check("Restore originals: identical, with the updated catalogue of the game", fingerprints(folder) == updated)

    folder = os.path.join(base, "KeysWithoutEnglish")
    write(folder, {"keys.exe": b"MZ" + bytes(300), rel % "fr_FR": po(french, "fr_FR"), rel % "es_ES": po(spanish, "es_ES")})
    before = fingerprints(folder)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("keys without a catalogue in the original language: the player is told which languages there are",
          not completed and outcome["outcome"].code == "NOT_SUPPORTED" and "French (fr)" in outcome["outcome"].reason
          and fingerprints(folder) == before)
    _path, completed, _outcome = automatic.analyze_and_translate(folder, "fr", "it", "fake", lines.append)
    now = {e.id: e.strings[0] for e in gettext_files.read(read(folder, rel % "it_IT")).entries}
    check("... and with French chosen as the original language it is translated from French",
          completed and now["menu.item3"] == "[it] Aller dans la salle 3")


def check_translated_files(base):
    """A game whose text files were translated on request before its catalogues were known (up to version 0.4.0): they
    are still followed, until "Restore originals"."""
    folder, silent = os.path.join(base, "Files"), lambda _m: None
    english = {"line%d" % i: "The old bridge number %d leads to the castle." % i for i in range(30)}
    write(folder, {"files.exe": b"MZ" + bytes(500), "data/texts.json": json.dumps(english).encode()})
    path, _completed, _outcome = automatic.analyze_and_translate(folder, "en", "it", "fake", silent, force=True)
    compass(folder)
    english["line30"] = "A new road leads to the harbor of the city."
    write(folder, {"data/texts.json": json.dumps(english).encode()})  # (an update of the game)
    path, completed, _outcome = automatic.analyze_and_translate(folder, "en", "it", "fake", silent, force=True)
    profile = automatic._read_profile(path)
    now = json.loads(read(folder, "data/texts.json"))
    check("text files translated on request by an earlier version: still followed, not left for the catalogues",
          completed and profile.get("engine") != "gettext" and now["line3"] == "[it] " + english["line3"]
          and [v["path"] for v in profile["file"]] == ["data/texts.json"])
    check("...with the texts that an update of the game added under new keys",
          now["line30"] == "[it] " + english["line30"])
    automatic.restore(folder, silent, outcome={})
    path, completed, _outcome = automatic.analyze_and_translate(folder, "en", "it", "fake", silent)
    check("...after Restore originals the catalogues are translated", completed
          and automatic._read_profile(path)["engine"] == "gettext"
          and json.loads(read(folder, "data/texts.json")) == english)


def check_official(base):
    lines = []
    messages = {"Take the lamp number %d" % i: "Prendi la lampada numero %d" % i for i in range(20)}
    folder = os.path.join(base, "Official")
    write(folder, {"lamp.exe": b"MZ" + bytes(300), "po/fr.po": po({k: "fr " + k for k in messages}, "fr"),
                   "po/it.po": po(messages, "it")})
    before = fingerprints(folder)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("a complete Italian catalogue: official language, no file written",
          not completed and outcome["outcome"].code == "OFFICIAL" and fingerprints(folder) == before)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append,
                                                                translate_anyway=True)
    now = {e.id: e.strings[0] for e in gettext_files.read(read(folder, "po/it.po")).entries}
    automatic.restore(folder, lines.append, outcome={})
    check("translated anyway: the game's Italian catalogue replaced, then put back identical",
          completed and now["Take the lamp number 3"].startswith("[it]") and fingerprints(folder) == before)

    folder = os.path.join(base, "Halfway")
    few = dict(list(messages.items())[:5])
    write(folder, {"lamp.exe": b"MZ" + bytes(300), "po/fr.po": po({k: "fr " + k for k in messages}, "fr"),
                   "po/it.po": po(few, "it")})
    before = fingerprints(folder)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    now = {e.id: e.strings[0] for e in gettext_files.read(read(folder, "po/it.po")).entries}
    automatic.restore(folder, lines.append, outcome={})
    check("an Italian catalogue left halfway is completed, its own translations stay",
          completed and now["Take the lamp number 3"] == "Prendi la lampada numero 3"
          and now["Take the lamp number 9"].startswith("[it]") and fingerprints(folder) == before)

    folder = os.path.join(base, "Few")
    write(folder, {"few.exe": b"MZ" + bytes(300), "po/fr.po": po({"Yes": "Oui"}, "fr")})
    before = fingerprints(folder)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("almost no texts: nothing is written", not completed and fingerprints(folder) == before)


def check_again(base):
    """Updates of the game around "Restore originals", a second language, a translation completed by the developers."""
    lines = []

    def translate(folder, dest="it"):
        return automatic.analyze_and_translate(folder, "auto", dest, "fake", lines.append)[1]

    def messages(folder, rel):
        return {e.id: e.strings[0] for e in gettext_files.read(read(folder, rel)).entries}

    def english(folder, *more):
        compass(folder, more)
        own = {k: k for k in [*TEXTS, *more] if isinstance(k, str) and "|" not in k}
        write(folder, {MO % "en": compiled(own, "en")})

    folder, new = os.path.join(base, "Again"), "A storm is coming from the north."
    english(folder)
    translate(folder)
    english(folder, new)  # the update replaces the English catalogue
    updated = read(folder, MO % "en")
    automatic.restore(folder, lines.append, outcome={})
    check("an update, then Restore originals: the new catalogue stays", read(folder, MO % "en") == updated)
    completed = translate(folder)
    check("...translated again: from the new catalogue", completed
          and messages(folder, MO % "en").get(new) == "[it] " + new)
    automatic.restore(folder, lines.append, outcome={})
    check("...Restore originals gives back the new catalogue, not the old one", read(folder, MO % "en") == updated)

    folder = os.path.join(base, "Second language")
    compass(folder)
    before = fingerprints(folder)
    translate(folder)
    translate(folder, "es")
    check("a second language: the folder of the first one goes away, the game would offer it without its texts",
          sorted(os.listdir(os.path.join(folder, "locale"))) == ["de", "en", "es", "fr"])
    automatic.restore(folder, lines.append, outcome={})
    check("...restored", fingerprints(folder) == before)

    # the usual words of the menus are the same in the developers' translation and in ours
    words = {"New game": "Nuova partita", "Load game": "Carica partita", "Options": "Opzioni", "Quit": "Esci",
             "Inventory": "Inventario", "Map": "Mappa", "Save": "Salva", "Continue": "Continua"}
    sentences = {"The door number %d is locked." % i: "La porta numero %d è chiusa a chiave." % i for i in range(8)}
    official = dict(words, **sentences)
    folder = os.path.join(base, "Completed")

    def lamp(done):
        write(folder, {"lamp.exe": b"MZ" + bytes(300), "po/fr.po": po({k: "fr " + k for k in official}, "fr"),
                       "po/it.po": po(done, "it")})

    class Translator:
        name = "fake"

        def translate_lines(self, texts, _origin, _dest):
            return [words.get(t) or t.replace("The door number", "La porta").replace("is locked", "è bloccata")
                    for t in texts]
    real = automatic.create_backend
    automatic.create_backend = lambda *_a, **_k: Translator()
    try:
        lamp(dict(list(words.items())[:3]))
        translate(folder)
        ours = messages(folder, "po/it.po")
        with open(os.path.join(folder, "po", "it.po"), "rb") as f:  # corrected with a program that signs the file
            edited = f.read().replace(b"X-Generator: PatchSmith", b"X-Generator: Editor").replace(
                "La porta 3 è bloccata.".encode(), "La porta 3 non si apre.".encode())
        write(folder, {"po/it.po": edited})
        translate(folder)
        check("our catalogue corrected by hand is not taken for one of the game",
              ours["The door number 3 is locked."] == "La porta 3 è bloccata." == messages(folder, "po/it.po")[
                  "The door number 3 is locked."] and not os.path.exists(
                  os.path.join(folder, "po", "it.po.patchsmith-originale.1")))
        lamp(official)
        updated = read(folder, "po/it.po")
        translate(folder)
    finally:
        automatic.create_backend = real
    check("a translation that the developers completed with an update: theirs stays in the game",
          messages(folder, "po/it.po")["The door number 3 is locked."] == sentences["The door number 3 is locked."])
    automatic.restore(folder, lines.append, outcome={})
    check("...Restore originals gives back the new one", read(folder, "po/it.po") == updated)


def check_interrupted(base):
    """A write that stops halfway: "Restore originals" brings everything back all the same."""
    folder = os.path.join(base, "Interrupted")
    compass(folder)
    before = fingerprints(folder)
    real, count = adapter_gettext.write_atomic, [0]

    def stops(path, data):
        if path.endswith(".mo"):
            count[0] += 1
            if count[0] == 2:
                raise PermissionError("the disk is full")
        real(path, data)

    adapter_gettext.write_atomic = stops
    try:
        automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
        stopped = False
    except OSError:
        stopped = True
    finally:
        adapter_gettext.write_atomic = real
    automatic.restore(folder, lambda _m: None, outcome={})
    check("an installation that stops halfway can be removed", stopped and fingerprints(folder) == before)

    # PatchSmith or the PC closed in the middle of a write: the temporary files stay there
    tmp = ".patchsmith-tmp"
    write(folder, {adapter_gettext.MANIFEST + tmp: b"{"})
    automatic.restore(folder, lambda _m: None, outcome={})
    only_manifest = fingerprints(folder) == before
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
    write(folder, {MO % "it" + tmp: b"\xde\x12"})
    automatic.restore(folder, lambda _m: None, outcome={})
    check("a write stopped by closing the program: nothing is left over", only_manifest
          and fingerprints(folder) == before)

    # a manifest changed by hand must not make PatchSmith remove files of the game
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
    path = os.path.join(folder, adapter_gettext.MANIFEST)
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    manifest["file"].update({"../outside.mo": "0", "compass.exe": before["compass.exe"], "C:/x.mo": "0"})
    manifest["folders"] += ["..", "", 7]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    automatic.restore(folder, lambda _m: None, outcome={})
    check("a manifest changed by hand: only PatchSmith's catalogues are removed", fingerprints(folder) == before)


def main(base):
    if os.path.exists(base):
        raise SystemExit("The test folder already exists: %s" % base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data")
    check_formats()
    check_plurals()
    check_names(base)
    check_flow(base)
    check_keys(base)
    check_translated_files(base)
    check_official(base)
    check_again(base)
    check_interrupted(base)
    shutil.rmtree(os.path.join(base, "data"), ignore_errors=True)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
