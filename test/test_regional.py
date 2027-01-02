"""Regional target languages: Brazilian Portuguese (pt-BR) and Latin American Spanish (es-419).

Usage: python -I test/test_regional.py <empty_temp_folder>
- the language of Windows, the menus, the codes and the comparison between varieties;
- the code each translator receives (Google, DeepL, MyMemory, the local model's prompt), without network;
- the codes in the games: language files and columns, XUnity, .NET satellites, Godot, Unity Localization, Unreal;
- the translation memory: the one in "pt" stays, the fixes made by hand come along;
- a game that has only the other variety: the official language is named, "Translate anyway" adds the chosen one.
"""
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import (adapter_csv, adapter_gamemaker, adapter_godot, adapter_unity, adapter_unity_loc,  # noqa: E402
                        adapter_unreal, adapter_xna, auto as automatic, backend, language, language_unreal,
                        official_language, project, steam, system)
import test_added_language  # noqa: E402  (data.win of a game that loads the languages by itself)
import test_gamemaker  # noqa: E402  (data.win builder)
import test_gamemaker_json as forager  # noqa: E402  (fake game with a JSON file per language)
import test_godot  # noqa: E402  (fake Godot game)
import test_limiter  # noqa: E402  (fake network and limiter)
import test_official_language  # noqa: E402  (fake appinfo.vdf)

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def test_switches():
    every = {c: language.switches(["On", "OFF", "off"], "en", c) for c in language.NAMES}
    check("On and Off of an option: two different words, with the capitals of the original (%d languages)"
          % sum(map(bool, every.values())), every["it"] == {"On": "S\u00ec", "OFF": "NO", "off": "no"}
          and every["pt-BR"] == every["pt"] and every["tr"]["OFF"] == "KAPALI" and not every["en"]
          and all(len(set(v.values())) == 3 or c in ("ja", "ko", "zh-CN", "zh-TW") for c, v in every.items() if v)
          and all(v["On"] != v["off"] for v in every.values() if v))
    check("... only if the game has both, and is in English", not language.switches(["On", "Go on"], "en", "it")
          and not language.switches(["On", "Off"], "fr", "it"))
    menu = language.in_menu(["English", "Fran\u00e7ais", "Options"], "en", "it")
    check("the game's language menu: the entry of its language becomes the one of the translation (%s)" % menu,
          menu == {"English": "Italiano"} and language.in_menu(["\u65e5\u672c\u8a9e", " English"], "ja", "it")
          == {"\u65e5\u672c\u8a9e": "Italiano"})
    check("... not 'English' alone or next to 'French': it may be a school subject",
          not language.in_menu(["English", "French", "Math"], "en", "it") and not language.in_menu(
              ["Deutsch", "Fran\u00e7ais"], "en", "it") and not language.in_menu(["English", "Deutsch"], "en", "xx"))


def test_languages():
    known = {0x0416: "pt-BR", 0x0816: "pt", 0x0C0A: "es", 0x040A: "es", 0x080A: "es-419", 0x2C0A: "es-419",
             0x380A: "es-419", 0x540A: "es-419", 0x580A: "es-419", 0x5C0A: "es-419", 0x0410: "it", 0x0404: "zh-TW",
             0x0804: "zh-CN", 0x0409: "en", 0x0436: "it"}
    real = language._windows_locale
    found = {}
    try:
        for number in known:
            language._windows_locale = lambda _n, x=number: real(x)
            found[number] = language.windows_language()
    finally:
        language._windows_locale = real
    wrong = {hex(n): c for n, c in found.items() if c != known[n]}
    check("Windows in Portuguese of Brazil -> pt-BR, in a Spanish of Latin America (Mexico, Argentina, Uruguay, Cuba, "
          "419...) -> es-419, the others as before (wrong: %s)" % wrong,
          not wrong or not sys.platform.startswith("win"))
    to, from_ = language.labels(), language.labels(with_auto=True)
    check("menus: in 'To' each regional language right after its own, in 'From' only the languages",
          to.index("Brazilian Portuguese (pt-BR)") == to.index("Portuguese (pt)") + 1
          and to.index("Latin American Spanish (es-419)") == to.index("Spanish (es)") + 1
          and not [e for e in from_ if "pt-BR" in e or "es-419" in e] and len(set(to)) == len(to))
    check("from the label (also translated, or typed) back to the code",
          all(language.code(language.label(c)) == c for c in language.NAMES)
          and language.code("Spagnolo latinoamericano (es-419)") == "es-419"
          and language.code("pt_br") == "pt-BR" and language.code("brazilian portuguese") == "pt-BR")
    check("varieties: Mexico and Argentina are es-419, Spain and Portugal the languages without a region",
          language.same_variety("es-MX", "es-419") and language.same_variety("es_AR", "es-419")
          and language.same_variety("es-ES", "es") and language.same_variety("pt-PT", "pt")
          and not language.same_variety("pt-BR", "pt") and not language.same_variety("es", "es-419")
          and language.same_language("pt-BR", "pt") and language.same_variety("en-GB", "en")
          and not language.same_variety("zh-TW", "zh-CN"))
    check("two codes of the same language: Norwegian 'nb', the old ones of Hebrew and Indonesian, Filipino",
          all(language.same_language(a, b) and language.same_variety(a, b) for a, b in (
              ("nb", "no"), ("nb_NO", "no"), ("iw", "he"), ("iw-IL", "he"), ("in", "id"), ("tl", "fil")))
          and language.best(["en", "nb-NO"], "no") == "nb-NO" and language.best(["no", "nb"], "no") == "no"
          and language.known_label("nb") == language.label("no")
          and not any(language.same_language(a, b) for a, b in (
              ("da", "no"), ("sv", "no"), ("it", "id"), ("hi", "he"))))
    check("the best among the game's languages: same variety first, then the other one",
          language.best(["pt-BR", "pt-PT"], "pt") == "pt-PT" and language.best(["pt-PT", "pt-BR"], "pt-BR") == "pt-BR"
          and language.best(["es-419", "es-ES"], "es") == "es-ES"
          and language.best(["es", "es-MX"], "es-419") == "es-MX"
          and language.best(["pt", "en"], "pt-BR") == "pt" and language.best(["pt-br"], "pt") == "pt-br"
          and language.best(["fr"], "pt-BR") is None)
    text = "Você não tem espaço suficiente para isso, volte quando estiver com menos itens"
    spanish = "El jugador tiene los objetos y la espada, pero no está en la mochila"
    check("checks after the translation: a Brazilian text is good for pt-BR and a Spanish one for es-419, and each is "
          "still recognized as wrong for the other",
          not language.obvious_language(text, "pt-BR") and not language.obvious_language(spanish, "es-419")
          and language.obvious_language(spanish, "pt-BR") == "es"
          and not project.entry_problems("You don't have enough space for this, come back when you have fewer items",
                                         text, "pt-BR")
          and project.entry_problems("You don't have enough space for this, come back when you have fewer items",
                                     "You don't have the space for this and you are here with the items", "pt-BR"))


def test_translators(base):
    sent = {}
    for code in ("pt-BR", "es-419", "pt", "es"):
        lim, clock = test_limiter.fake_limiter(base, name="g-%s.json" % code)
        opener = test_limiter.Opener(test_limiter.google_echo, clock)
        backend.GoogleFree(log=silent, opener=opener, limiter=lim).translate_lines(["hello"], "en", code)
        req = opener.requests[0]
        q = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        sent[code] = q["tl"][0]
    check("Google: only the codes it surely knows (%s)" % sent,
          sent == {"pt-BR": "pt", "es-419": "es", "pt": "pt", "es": "es"})
    check("DeepL: PT-BR and ES-419 as targets, PT and ES as sources",
          [backend._deepl_language(c, True) for c in ("pt-BR", "pt", "es-419", "es")]
          == ["PT-BR", "PT-PT", "ES-419", "ES"]
          and [backend._deepl_language(c, False) for c in ("pt-BR", "es-419")] == ["PT", "ES"])
    lim, clock = test_limiter.fake_limiter(base, "mymemory", name="mm.json")
    opener = test_limiter.Opener(lambda _r: test_limiter.Response(json.dumps(
        {"responseData": {"translatedText": "olá"}, "responseStatus": 200, "quotaFinished": False}).encode()), clock)
    backend.MyMemory("", log=silent, opener=opener, limiter=lim).translate_lines(["hello"], "en", "pt-BR")
    check("MyMemory: the code as it is (en|pt-BR)", "langpair=en%7Cpt-BR" in opener.requests[0].full_url)

    prompts = []

    class Server:
        def launch(self):
            pass

        def call(self, path, data=None, timeout=180):
            if path == "/api/chat":
                prompts.append(data["messages"][0]["content"])
                return {"message": {"content": "Não"}, "done_reason": "stop"}
            return {"models": []}
    for code in ("pt-BR", "es-419", "pt"):
        backend.Local("4b", log=silent, server=Server()).translate_lines(["No"], "en", code)
    check("local model: the name of the variety and a code TranslateGemma knows (pt-BR; es-MX for es-419)",
          "English (en) to Brazilian Portuguese (pt-BR) translator" in prompts[0]
          and [p for p in prompts if "English (en) to Latin American Spanish (es-MX) translator" in p]
          and "English (en) to Portuguese (pt) translator" in prompts[-1])


def test_codes_in_games(base):
    path = adapter_gamemaker.path_language
    names = {"local/brazilian.json": "pt-BR", "local/portuguese.json": "pt", "portuguese_br.json": "pt-BR",
             "pt_br/ui.json": "pt-BR", "stringsBR.json": "pt-BR", "stringsPT.json": "pt",
             "lang/es-419/ui.json": "es-419", "spanish_latam.json": "es-419", "es_mx.json": "es-419",
             "spanish.json": "es", "es/save_419.json": "es",
             "lang/pt/abra.json": "pt", "chinese_traditional.json": "zh-TW", "local/english.json": "en"}
    wrong = {n: path(n) for n, c in names.items() if path(n) != c}
    check("language files: the variety from the name (wrong: %s)" % wrong, not wrong)
    check("files of the two varieties belong to the same family",
          adapter_gamemaker.family("local/brazilian.json") == adapter_gamemaker.family("local/portuguese.json")
          and adapter_gamemaker.family("portuguese_brazil.json") == adapter_gamemaker.family("english.json")
          and adapter_gamemaker.family("lang/es-419/ui.json") == adapter_gamemaker.family("lang/en/ui.json"))
    check("columns of a CSV table: 'Português (Brasil)', 'Spanish (Latin America)', 'ptBR'",
          [adapter_csv.column_language(n) for n in ("Português (Brasil)", "Spanish (Latin America)", "ptBR",
                                                    "Português", "es-419")]
          == ["pt-BR", "es-419", "pt-BR", "pt", "es-419"])
    check("a Brazilian or Mexican game: its file is the original also with From = Portuguese or Spanish",
          adapter_gamemaker.choose_sources({"l/brazilian.json": "pt-BR", "l/english.json": "en"}, "pt")[0]
          == ["l/brazilian.json"])
    here = os.path.join(base, "names")
    os.makedirs(here)
    check("file of the added language: a name of its own, not the one of the other variety",
          [adapter_gamemaker.new_language_name(c, here) for c in ("pt", "pt-BR", "es", "es-419")]
          == ["português.json", "português_brasil.json", "español.json", "español_latinoamérica.json"])

    v = adapter_unity._config_values("en", "pt-BR", url="http://127.0.0.1:1/")
    check("XUnity: the regional code with PatchSmith's translator (its folder too: Translation/pt-BR)",
          v["General"]["Language"] == "pt-BR" and v["Service"]["Endpoint"] == "CustomTranslate"
          and "pt-BR" in adapter_unity._config_values("en", "pt-BR")["General"].values())
    real = adapter_unity.configure, adapter_unity.disable_service, adapter_unity.google_free
    calls, lines = [], []
    adapter_unity.configure = lambda folder, src, a, url=None, google=True, **_: calls.append((a, url, google))
    adapter_unity.disable_service = lambda _f: False
    adapter_unity.google_free = lambda: True
    try:
        for code in ("pt", "pt-BR", "es-419"):
            adapter_unity._configure_translator(here, {}, "en", code, False, "x", lines.append)
    finally:
        adapter_unity.configure, adapter_unity.disable_service, adapter_unity.google_free = real
    check("XUnity on its own: Google only for the codes it knows (it stops with an error for the regional ones), and "
          "the log says so", calls == [("pt", None, True), ("pt-BR", None, False), ("es-419", None, False)]
          and len([x for x in lines if "can't translate new phrases into" in x]) == 2)

    game = {"neutral_language": "en-US", "bases": {"X": ["de"]}}
    check(".NET satellites: the language without a region (every region without its own falls back to it)",
          adapter_xna.cultures_to_create(game, "en", "pt-BR") == ["pt"]
          and adapter_xna.cultures_to_create(game, "en", "es-419") == ["es"])
    check(".NET satellites: with the official Portuguese already there, the one of Brazil next to it",
          adapter_xna.cultures_to_create(dict(game, bases={"X": ["pt"]}), "en", "pt-BR") == ["pt-BR"]
          and adapter_xna.cultures_to_create(dict(game, bases={"X": ["pt-BR"]}), "en", "pt-BR") == []
          and adapter_xna.cultures_to_create(dict(game, bases={"X": ["pt"]}), "en", "pt") == [])
    check("Unity Localization: a bundle named with es-419",
          adapter_unity_loc._TABLE.match("localization-string-tables-spanish(es-419)_assets_all.bundle").group(1)
          == "es-419")
    check("Unreal: name of the added package with the regional code, and the culture among the game's ones",
          "pt-BR" in adapter_unreal.pak_name("pt-BR")
          and language_unreal.target_tag(["en", "pt-PT", "pt-BR"], "pt-BR") == "pt-BR"
          and language_unreal.target_tag(["en", "es-MX", "es-ES"], "es-419") == "es-MX")

    additions = {}
    for code, present in (("pt-BR", ["en", "de"]), ("es-419", ["en"]), ("pt-BR", ["en", "pt"]),
                          ("pt-BR", ["en", "pt-BR"]), ("es-419", ["en", "es"])):
        folder = os.path.join(base, "godot-%d" % len(additions))
        os.makedirs(folder)
        adapter_godot.install(folder, "en", {"a": "b"}, code, silent, present=present)
        with open(os.path.join(folder, adapter_godot.DICTIONARY), encoding="utf-8") as f:
            additions[code, tuple(present)] = json.load(f)["additions"]
    check("Godot: pt_BR, and es for es-419 (Godot has only regions of two letters); a language the game already has is "
          "not added", list(additions.values()) == [["pt_BR"], ["es"], ["pt_BR"], [], []])


def fake_forager(base, name, extra, loads_folder=False):
    """A copy of the fake Forager with other official languages: {file name: texts}. loads_folder: the game loads all
    the files of the folder by itself (the translation becomes a new language)."""
    game = os.path.join(base, name)
    local = os.path.join(game, "local")
    os.makedirs(local)
    texts = dict({"english": forager.EN, "french": forager.FR, "german": forager.DE}, **extra)
    for language_name, data in texts.items():
        with open(os.path.join(local, language_name + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    latin = set(chr(c) for c in range(32, 127)) | set("àèéìíòóùÀÈÉÌÒÙçâêôûœëïüöãõáúÇÃÕÁÚñÑ")
    letters = test_added_language.CHAR_MAP
    with open(os.path.join(game, "data.win"), "wb") as f:
        f.write(test_added_language.data_win(["local/*.json", letters], [("sprFont", len(letters))]) if loads_folder
                else test_gamemaker.data_win([("fntText", latin)]))
    open(os.path.join(game, "Forager.exe"), "wb").write(b"MZ")
    return game


def test_memory(base):
    """A game translated into 'pt' with an earlier version, then into 'pt-BR'."""
    game = fake_forager(base, "Memory Game", {})
    path, completed, _ = automatic.analyze_and_translate(game, "auto", "pt", "fake", silent)
    profile = json.load(open(path, encoding="utf-8"))
    memory = project.memory_path(profile)
    # (the test translator has memories of its own: these are the ones of a real translation)
    machine = {"wood": "madeira", "coal": "carvão", "WARNING:": "AVISO:"}
    for file, data in ((memory, dict(machine, coal="hulha")), (memory[:-5] + ".automatiche.json", machine)):
        with open(file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    before = {f: open(f, "rb").read() for f in (memory, memory[:-5] + ".automatiche.json")}
    lines = []
    path2, completed2, _ = automatic.analyze_and_translate(game, "auto", "pt-BR", "fake", lines.append)
    new = json.load(open(path2, encoding="utf-8"))
    new_memory = project.memory_path(new)
    fixes = json.load(open(new_memory, encoding="utf-8")) if os.path.exists(new_memory) else {}
    p = project.Project(path2, silent)
    check("from 'pt' to 'pt-BR': same profile, a memory of its own next to the old one, which has not changed",
          completed and completed2 and path2 == path and new["target_language"] == "pt-BR"
          and os.path.basename(new_memory).endswith(".pt-BR.json")
          and before == {f: open(f, "rb").read() for f in before})
    check("the fixes made by hand come along (and only those), still recognized as fixes, with a line in the log",
          fixes == {"coal": "hulha"} and p.memory.get("coal") == "hulha" and not p.is_machine("coal")
          and any("Corrections made by hand in Portuguese (pt)" in x for x in lines))
    with open(new_memory, "w", encoding="utf-8") as f:
        json.dump({"coal": "carvão mineral"}, f, ensure_ascii=False)
    automatic.analyze_and_translate(game, "auto", "pt-BR", "fake", silent)
    check("a memory already there is not touched by the old one",
          json.load(open(new_memory, encoding="utf-8")) == {"coal": "carvão mineral"})
    check("the shared memory is one per variety",
          project.shared_path("en", "pt-BR") != project.shared_path("en", "pt"))
    automatic.analyze_and_translate(game, "auto", "pt", "fake", silent)
    check("back to 'pt': everything as it was", p.memory is not None
          and project.Project(path, silent).memory == dict(machine, coal="hulha"))
    automatic.restore(game, silent)


def test_official(base):
    other = {k: "pt " + v for k, v in forager.EN.items()}
    game = fake_forager(base, "Portuguese Game", {"portuguese": other}, loads_folder=True)
    before = forager.fingerprints(os.path.join(game, "local"))
    path, _, d = automatic.analyze_and_translate(game, "auto", "pt-BR", "fake", silent)
    e = d["outcome"]
    lines = " ".join(e.extra.get("lines") or ())
    check("only the Portuguese of Portugal, chosen the Brazilian one: the official language is said, with its name",
          not path and e.code == "OFFICIAL" and e.extra.get("official_language")
          and "official translation in Portuguese (pt) (you chose Brazilian Portuguese (pt-BR))" in e.reason
          and "Portuguese (pt)" in lines and forager.fingerprints(os.path.join(game, "local")) == before)
    r = official_language.detect(game, "pt", "GameMaker")
    check("chosen 'pt': as before, no mention of varieties", r["present"] is True
          and official_language.message(r, "pt")[0] == "The game already has an official translation in Portuguese "
          "(pt): it's better than an automated translation.")
    path, completed, d = automatic.analyze_and_translate(game, "auto", "pt-BR", "fake", silent, translate_anyway=True)
    local = os.path.join(game, "local")
    added = set(os.listdir(local)) - set(before)
    check("Translate anyway: the Brazilian one is added next to it, the official one stays as it is (%s)"
          % ascii(added), path and completed and d["outcome"].code == "OK" and "português_brasil.json" in added
          and {k: v for k, v in forager.fingerprints(local).items() if k in before} == before)
    automatic.restore(game, silent)
    check("Restore originals: the folder is as before", forager.fingerprints(local) == before)

    brazilian = fake_forager(base, "Brazilian Game", {"brazilian": other})
    _, _, d = automatic.analyze_and_translate(brazilian, "auto", "pt-BR", "fake", silent)
    _, _, d2 = automatic.analyze_and_translate(brazilian, "auto", "pt", "fake", silent)
    check("the game has the Brazilian one: official for pt-BR; for 'pt' it is named",
          d["outcome"].code == "OFFICIAL" and "you chose" not in d["outcome"].reason
          and "in Brazilian Portuguese (pt-BR) (you chose Portuguese (pt))" in d2["outcome"].reason)

    # Godot: the language is found among the tables (without a check on the files before)
    godot = os.path.join(base, "GodotItalian")
    test_godot.game(godot, with_italian=True)
    path, completed, d = automatic.analyze_and_translate(godot, "auto", "it", "fake", silent)
    d1 = d["outcome"]
    path, completed, d = automatic.analyze_and_translate(godot, "auto", "it", "fake", silent, translate_anyway=True)
    with open(os.path.join(godot, adapter_godot.DICTIONARY), encoding="utf-8") as f:
        dictionary = json.load(f)
    check("Godot with the language already there: 'Translate anyway' is proposed, and it works (in place of the "
          "original language only)", d1.code == "OFFICIAL" and "translate_anyway" in d1.actions and completed
          and dictionary["language"] == "en" and dictionary["additions"] == [])
    automatic.restore(godot, silent, outcome={})

    # Steam: the variety from its list
    root = os.path.join(base, "Steam")
    os.makedirs(os.path.join(root, "appcache"))
    for appid, name, supported in (("100", "Only Portuguese", ["portuguese"]),
                                   ("101", "Both", ["portuguese", "brazilian"]),
                                   ("102", "Only Latam", ["latam"]), ("103", "None", ["english"])):
        os.makedirs(os.path.join(root, "steamapps", "common", name))
        with open(os.path.join(root, "steamapps", "appmanifest_%s.acf" % appid), "w") as f:
            f.write('"AppState"\n{\n\t"appid"\t\t"%s"\n\t"name"\t\t"%s"\n\t"installdir"\t\t"%s"\n}\n'
                    % (appid, name, name))
    with open(os.path.join(root, "appcache", "appinfo.vdf"), "wb") as f:
        f.write(test_official_language.appinfo({int(a): {"common": {
            "name": n, "type": "Game", "supported_languages": {x: {"supported": "true"} for x in ls}}}
            for a, n, ls in (("100", "Only Portuguese", ["english", "portuguese"]),
                             ("101", "Both", ["english", "portuguese", "brazilian"]),
                             ("102", "Only Latam", ["english", "latam"]), ("103", "None", ["english"]))}))
    real = steam.steam_folder
    steam.steam_folder = lambda: root
    try:
        def found(name, code):
            r = official_language.detect(os.path.join(root, "steamapps", "common", name), code)
            return r["present"], r["language"]
        results = [found("Only Portuguese", "pt-BR"), found("Both", "pt-BR"), found("Both", "pt"),
                   found("Only Latam", "es-419"), found("Only Latam", "es"), found("None", "pt-BR")]
    finally:
        steam.steam_folder = real
    check("Steam: the chosen variety if there is, otherwise the other one, by name (%s)" % results,
          results == [(True, "pt"), (True, "pt-BR"), (True, "pt"), (True, "es-419"), (True, "es-419"), (False, None)])
    check("'already in': the game's language is named, not the chosen variety",
          language.already_label("es", "es-419") == "Spanish (es)"
          and language.already_label("it", "it") == "Italian (it)"
          and language.already_label("auto", "pt-BR") == "Brazilian Portuguese (pt-BR)")


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base)
    project.PROJECT_FOLDER = os.path.join(base, "patchsmith")
    project.DATA_ROOT = project.PROJECT_FOLDER  # the user's data here too
    automatic.PROFILES_FOLDER = os.path.join(base, "patchsmith", "profiles")
    os.makedirs(automatic.PROFILES_FOLDER)
    os.makedirs(os.path.join(base, "patchsmith", "memory"))
    os.environ["LOCALAPPDATA"] = os.path.join(base, "LocalAppData")
    steam.steam_folder = lambda: None
    system.game_open = project.game_open = lambda _c: False

    test_languages()
    test_switches()
    test_translators(base)
    test_codes_in_games(base)
    test_memory(base)
    test_official(base)

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
