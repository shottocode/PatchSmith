"""Test of the local translator (Ollama + TranslateGemma) without network and without a graphics card.

Usage: python -I test/test_local.py <empty_temp_folder>
- level 1: Local backend with an in-memory simulated server (scripted answers);
- level 2: ollama.Server that starts and closes a simulated Ollama (test/fake_ollama.py) on 127.0.0.1.
"""
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_ollama  # noqa: E402
from patchsmith import backend, interruption, ollama, project  # noqa: E402
from patchsmith.project import Project  # noqa: E402
from patchsmith.text import DETAIL  # noqa: E402

OUTCOMES = []
HERE = os.path.dirname(os.path.abspath(__file__))


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


class FakeServer:
    """Instead of ollama.Server: answers the translations with the function 'translate(text, options)'."""

    def __init__(self, translate, error=None):
        self.translate = translate
        self.error = error
        self.requests = []
        self.closed = False
        self.unloaded = False  # model removed from the graphics card (keep_alive 0)
        self.active = False

    def launch(self):
        self.active = True

    def call(self, path, data=None, timeout=180):
        if self.error:
            raise self.error
        if fake_ollama.request_prompt(data or {}):
            text = fake_ollama.request_text(data)
            self.requests.append((text, data))
            response = self.translate(text, data["options"])
            if isinstance(response, BaseException):
                raise response
            if isinstance(response, tuple):
                content, end = response
            else:
                content, end = response, "stop"
            return fake_ollama.answer(data, content, end, eval_count=20, eval_duration=500_000_000,
                                      prompt_eval_count=60)
        if path == "/api/generate" and data.get("keep_alive") == 0:
            self.unloaded = True
        if path == "/api/ps":
            return {"models": [{"name": "translategemma:4b-it-q4_K_M", "size": 100, "size_vram": 100}]}
        return {}

    def close(self):
        self.closed = True


def http_error(code, body):
    import io
    import urllib.error
    return urllib.error.HTTPError("http://127.0.0.1", code, "x", {}, io.BytesIO(body))


def local(translate, error=None, key="4b"):
    server = FakeServer(translate, error)
    b = backend.Local(key, log=silent, server=server)
    return b, server


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base)
    project.PROJECT_FOLDER = os.path.join(base, "patchsmith")
    project.DATA_ROOT = project.PROJECT_FOLDER  # the user's data here too
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))

    # --- 1. normal translation: one request per line, TranslateGemma's official prompt
    b, server = local(lambda t, o: "IT " + t)
    outcome = b.translate_lines(["Start game", "Quit"], "en", "it")
    text, data = server.requests[0]
    check("one request per line, official prompt (English (en) to Italian (it)), temperature 0",
              outcome == ["IT Start game", "IT Quit"] and len(server.requests) == 2
              and "English (en) to Italian (it) translator" in data["messages"][0]["content"]
              and data["options"]["temperature"] == 0 and data["options"]["num_ctx"] == 2048
              and data["stream"] is False)

    # --- 2. checks and second attempt
    cases = {
        "surrounding text": (lambda t, o: "Translation: Inizia" if o["temperature"] == 0 else "Inizia", "Inizia"),
        "wrong script": (lambda t, o: "开始游戏", ""),
        "model refusal": (lambda t, o: "I cannot translate this.", ""),
        "repetitions": (lambda t, o: "gioco gioco gioco gioco gioco", ""),
        "line break added": (lambda t, o: "Inizia\nla partita", "Inizia la partita"),
        "not translated": (lambda t, o: t, ""),
    }
    for name, (translate, expected) in cases.items():
        b, server = local(translate)
        original = {"different numbers": "Deal 50 damage", "not translated": "Start the game with your friends"}.get(
            name, "Start the game")
        check("check '%s': %s" % (name, "answer used (fixed or retried)" if expected
                                           else "stays in the original"),
                  b.translate_lines([original], "en", "it") == [expected])
    responses = iter(["Infliggi 5 danni", "Infliggi 50 danni"])
    b, server = local(lambda t, o: next(responses))
    numbers = b.translate_lines(["Deal 50 damage"], "en", "it")
    check("numbers changed by the model: second attempt with the numbers fix in the prompt",
              numbers == ["Infliggi 50 danni"]
              and backend.NUMBERS_FIX in server.requests[1][1]["messages"][0]["content"]
              and backend.NUMBERS_FIX not in server.requests[0][1]["messages"][0]["content"])
    check("numbers written in words: '1 or more' -> 'uno o piu'' accepted; 'un', 'sei' (ambiguous) not",
              not backend.translation_problems("You have 1 or more mods", "Hai uno o più mod", "it")
              and backend.translation_problems("lose 1 max H", "perdi un po' di salute", "it")
              and backend.translation_problems("gain 6 slots", "sei più forte", "it"))
    b, server = local(lambda t, o: ("Inizia la parti", "length") if o["num_predict"] < 100 else "Inizia la partita")
    outcome = b.translate_lines(["Start the game"], "en", "it")
    check("truncated answer (done_reason 'length'): retries with more room",
              outcome == ["Inizia la partita"] and server.requests[-1][1]["options"]["num_predict"] >= 100)
    b, server = local(lambda t, o: '"Inizia"')
    check("quotes added by the model removed", b.translate_lines(["Start"], "en", "it") == ["Inizia"])
    cleanup_cases = [("building", "edificio; costruzione; costruire.", "edificio"),
               ("spellbind", "incantare, affascinare, rapire.", "incantare"),
               ("swords and stuff", "spade, scudi, ecc.", "spade, scudi, ecc."),
               ("antlers", "corna (di cervo, alce, ecc.)", "corna"),
               ("golden boots", "scarpe dorate.", "scarpe dorate"),
               ("awarded only to those", "conferito esclusivamente a coloro che...", "conferito esclusivamente a coloro che"),
               ("why?!", "Perché?!", "perché?!"), ("uh oh!", "Oh, no!", "oh, no!"), ("Start", "Inizia.", "Inizia"),
               ("loading...", "caricamento...", "caricamento..."), ("U.S. army", "esercito U.S.A.", "esercito U.S.A."),
               ("Press (A) to jump.", "Premi (A) per saltare.", "Premi (A) per saltare.")]
    b, server = local(lambda t, o: "x")
    cleanup_cases += [  # a line of dialogue split into sentences: one quote stays alone
        ('"I must hurry...', '"Devo sbrigarmi..."', '"Devo sbrigarmi...'),
        ('"I must hurry...', 'Devo sbrigarmi...', '"Devo sbrigarmi...'),
        ('She can\'t be far."', 'Non può essere lontana.', 'Non può essere lontana."'),
        ('She can\'t be far."', '"Non può essere lontana."', 'Non può essere lontana."'),
        ('“She can\'t be far.', '«Non può essere lontana.»', '«Non può essere lontana.'),
        ('"Stop!" he said.', '"Fermo!" disse.', '"Fermo!" disse.'),
        ('"Where to, little one?"', '"Dove vai, piccolina?".', '"Dove vai, piccolina?"'),
        ('A 5" blade', 'Una lama da 5"', 'Una lama da 5"'),
        ('Blade: 5"', 'Lama: 5 pollici', 'Lama: 5 pollici'),
    ]
    wrong = [(o, b._clean(t, o)) for o, t, expected in cleanup_cases if b._clean(t, o) != expected]
    check("cleanup of what the model adds (alternatives, notes, period, ellipsis, capital letter) without "
              "touching the rest%s" % (": %s" % wrong if wrong else ""), not wrong
              and b._clean("Schwert", "sword", "de") == "Schwert")

    # --- 2b. no false rejections: ordinary sentences, Asian languages, numbers written in the local style, quotes
    good_ones = [("Here, take this.", "Ecco, prendi questo.", "it"), ("Sorry, the shop is closed.",
             "Mi dispiace, il negozio è chiuso.", "it"), ("Can't carry more!", "Non posso portarne altri!", "it"),
             ("Notes", "Note", "it"), ("Start the game with your friends", "与朋友一起开始游戏", "zh"),
             ("暴击率", "Probabilità di colpo critico", "it"), ("Costs 1000 gold", "Costa 1.000 monete d'oro", "it"),
             ("Costs 1,000 gold", "Costa 1000 monete", "it"), ("Reach level 10", "レベル１０に到達", "ja"),
             ("Level 1.5", "Livello 1,5", "it")]
    rejected = [(o, backend.translation_problems(o, t, d)) for o, t, d in good_ones
                if backend.translation_problems(o, t, d)]
    check("checks: no false rejections (Ecco/Mi dispiace, Chinese and Japanese, 1.000, full-width digits)%s"
              % (": %s" % rejected if rejected else ""), not rejected)
    b, server = local(lambda t, o: "x")
    kept = [("\"Stay a while.\"", "«Resta un po'.»", "«Resta un po'.»"), ("你好朋友", "Ciao, amico", "Ciao, amico"),
              ("攻撃力（ATK）", "Attacco (ATK)", "Attacco (ATK)"), ("「こんにちは。」", "\"Ciao.\"", "\"Ciao.\"")]
    altered = [(o, b._clean(t, o)) for o, t, expected in kept if b._clean(t, o) != expected]
    check("cleanup: quotes of another style and Chinese/Japanese texts left intact%s"
              % (": %s" % altered if altered else ""), not altered)

    # --- 2c. text left unchanged: retried once; if it stays unchanged it is a name and it is kept
    b, server = local(lambda t, o: t if o["temperature"] == 0 else "Apri la porta")
    first = b.translate_lines(["Open the door"], "en", "it")
    b, server = local(lambda t, o: t)
    name = b.translate_lines(["Katherine"], "en", "it")
    check("echo of the original: second attempt; the same twice (a name) is kept",
              first == ["Apri la porta"] and name == ["Katherine"] and len(server.requests) == 2)

    # --- 2d. a single line too slow (time runs out) but server alive: only that one is left untranslated
    b, server = local(lambda t, o: TimeoutError("timed out") if t == "Long dialogue" else "IT " + t)
    lines = b.translate_lines(["Alpha", "Long dialogue", "Omega"], "en", "it")
    check("line that goes past the time limit: stays in the original, the others are translated",
              lines == ["IT Alpha", "", "IT Omega"])
    b, server = local(lambda t, o: "x", ConnectionResetError())
    try:
        b.translate_lines(["Alpha"], "en", "it")
        went_down = False
    except backend.BackendError:
        went_down = True
    check("server down: error (the translation stops and resumes at the next run)", went_down)

    # --- 3. lost placeholders: the last attempt goes back to PatchSmith, which re-translates the pieces between codes
    profile = os.path.join(base, "profile.json")
    json.dump({"name": "test", "game_folder": base, "source_language": "en", "target_language": "it",
               "file": []}, open(profile, "w"))
    p = Project(profile, silent)

    def loses(text, options):
        return text.replace("[[0]]", "").replace("Hello", "Ciao").replace("welcome", "benvenuto").strip()
    b, server = local(loses)
    p.translate_texts(["Hello {name}, welcome"], b, "en", "it")
    check("placeholder lost by the model: the final translation still has {name}",
              p.memory.get("Hello {name}, welcome") == "Ciao {name}, benvenuto" and server.unloaded)

    # --- 3a. context per line: key (without number) and official translations, line by line if the lines match
    b, server = local(lambda t, o: "meteo" if t == "weather" else "IT " + t)
    p.memory = {}
    contexts = {"weather": {"key": "configWeather", "references": {"fr": "météo", "es": "clima"}},
                "first line\nsecond line": {"key": "dialogue", "references": {"fr": "une seule ligne"}},
                "a\nb": {"key": "x", "references": {"fr": "riga a\nriga b"}}}
    p.translate_texts(list(contexts), b, "en", "it", contexts)
    prompt = {t: d["messages"][0]["content"] for t, d in server.requests}
    check("context in the prompt: key and official translations; different lines -> no reference",
              'identifier "configWeather"' in prompt["weather"] and "French: météo; Spanish: clima" in prompt["weather"]
              and "French" not in prompt["first line"] and 'identifier "dialogue"' in prompt["first line"]
              and "French: riga a" in prompt["a"] and "French: riga b" in prompt["b"]
              and p.memory["weather"] == "meteo")
    # a word whose meaning is only of this game: not taken from the other games, nor given to them
    path = project.shared_path("en", "it")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    before = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    json.dump(dict(before, Escape="Fuga", Enter="Entra"), open(path, "w", encoding="utf-8"))
    p.memory = {}
    b, server = local(lambda t, o: {"Escape": "Esc", "Tab": "Tabulatore"}.get(t, "IT " + t))
    p.translate_texts(["Escape", "Tab", "Enter", "Sword"], b, "en", "it", {
        t: {"key": "keyboard: %s key" % t, "references": {}, "space": None, "own": True} for t in ("Escape", "Tab")})
    after = json.load(open(path, encoding="utf-8"))
    check("the name of a key does not come from the shared memory of the games and does not go into it", (
        p.memory == {"Escape": "Esc", "Tab": "Tabulatore", "Enter": "Entra", "Sword": "IT Sword"}
        and after["Escape"] == "Fuga" and "Tab" not in after and after["Sword"] == "IT Sword"))
    json.dump(before, open(path, "w", encoding="utf-8"))
    b, server = local(lambda t, o: "configWeather")
    check("the model writes the key instead of translating -> rejected",
              b.translate_lines(["weather"], "en", "it", [{"key": "configWeather"}]) == [""])
    seen_prompts = []

    class ServerPrompt(FakeServer):
        def call(self, path, data=None, timeout=180):
            if fake_ollama.request_prompt(data or {}):
                seen_prompts.append(fake_ollama.request_prompt(data))
            return FakeServer.call(self, path, data, timeout)

    def second_prompt(responses):
        server = ServerPrompt(lambda t, o: responses[min(len(seen_prompts), len(responses)) - 1])
        seen_prompts.clear()
        return backend.Local("4b", log=silent, server=server)
    b = second_prompt(["saque", "saccheggio"])
    copy_dir = b.translate_lines(["looting"], "en", "it", [{"key": "skillName", "references": {"pt": "saque"}}])
    check("official translation copied (e.g. from Portuguese): rejected, new attempt without references",
              copy_dir == ["saccheggio"] and "saque" in seen_prompts[0] and "saque" not in seen_prompts[1])
    b = second_prompt(["configWeather", "meteo"])
    key = b.translate_lines(["weather"], "en", "it", [{"key": "configWeather"}])
    check("key copied: new attempt without the key in the prompt",
              key == ["meteo"] and "configWeather" in seen_prompts[0] and "configWeather" not in seen_prompts[1])
    b = second_prompt(["le monete valgono il doppio!", "coins are worth 200% more!", "valgono il triplo!"])
    check("text left unchanged only at the last attempt (after a rejection): still to redo, it is not a translation",
              b.translate_lines(["coins are worth 200% more!"], "en", "it") == [""])
    b = second_prompt(["[[0]]Compagno Sigillo", "[[0]]Compagno[[1]] Sigillo"])
    markers = b.translate_lines(["[[0]]Companion[[1]] Seal"], "en", "it")
    check("codes lost by the model: second attempt with the instruction about codes",
              markers == ["[[0]]Compagno[[1]] Sigillo"] and backend.PLACEHOLDER_FIX in seen_prompts[1])
    b, server = local(lambda t, o: "[[0]] Attacchi [[1]] ti danno [[2]\u3015evitare [[3]\u3015 danni")
    check("codes damaged by the model ('[[2]\u3015', '[0]'): restored; those written in the original are not",
              b.translate_lines(["[[0]]Backstabs[[1]] grant [[2]]Evade[[3]] damage"], "en", "it")
              == ["[[0]] Attacchi [[1]] ti danno [[2]]evitare [[3]] danni"]
              and b._clean("Premi [1] per saltare [[0]]", "Press [1] to jump [[0]]") == "Premi [1] per saltare [[0]]")
    check("numbers: 'una' for 1 if the original has no article that explains it; digit that translates 'one'",
              not backend.translation_problems("appear 1 rarity higher", "appaiono con una rarità superiore", "it")
              and backend.translation_problems("deals 1 damage to a target", "infligge danni a una creatura", "it")
              and not backend.translation_problems("restore one [[7]] on hit", "ripristina 1 [[7]] al colpo", "it"))
    check("letters that are not Italian (e.g. 'crânio' from Portuguese): rejected",
              "letters from another language" in backend.translation_problems("great skull", "crânio grande", "it")
              and not backend.translation_problems("so is it", "così è", "it"))

    # --- 3b. Stop during the fallback: the good translations of the same group stay in the translation memory
    def loses_and_stops(text, options):
        if "[[0]]" not in text and text in ("Hello", ", welcome"):  # we are in the fallback
            interruption.request_stop()
        return loses(text, options) if "[[0]]" in text else "IT " + text
    b, server = local(loses_and_stops)
    p.memory = {}
    if os.path.exists(project.shared_path("en", "it")):  # short texts already seen in the earlier cases
        os.remove(project.shared_path("en", "it"))
    try:
        p.translate_texts(["Start game", "Quit", "Hello {name}, welcome"], b, "en", "it")
        stopped = False
    except interruption.Interrupted:
        stopped = True
    interruption.reset()
    check("Stop during the placeholder fallback: the other translations of the group are saved",
              stopped and p.memory.get("Start game") == "IT Start game" and p.memory.get("Quit") == "IT Quit")

    # --- 3c. lines in parallel: same order of the lines; with Stop the lines already done stay
    b, server = local(lambda t, o: "IT " + t)
    b.parallel = 3
    lines = ["riga %d" % i for i in range(20)]
    check("lines translated 3 at a time: result in the same order", b.translate_lines(lines, "en", "it")
              == ["IT " + r for r in lines])

    def stop_at_fifth(text, options):
        if text == "riga 5":
            interruption.request_stop()
        return "IT " + text
    b, server = local(stop_at_fifth)
    b.parallel = 3
    try:
        b.translate_lines(lines, "en", "it")
        partials = None
    except interruption.Interrupted as e:
        partials = e.partials
    interruption.reset()
    check("Stop with parallel lines: it stops, the lines already translated stay in their place",
              partials is not None and len(partials) == 20 and partials[0] == "IT riga 0" and partials[-1] == ""
              and all(p in ("", "IT " + r) for p, r in zip(partials, lines)))

    # --- 3d. shared translation memory: the short texts translated for one game serve the others; so do hand fixes
    def game_profile(name):
        path = os.path.join(base, name + ".json")
        json.dump({"name": name, "game_folder": base, "source_language": "en", "target_language": "it",
                   "file": []}, open(path, "w"))
        return Project(path, silent)
    first = game_profile("game-one")
    b, server = local(lambda t, o: "IT " + t)
    first.translate_texts(["options", "back", "a long sentence that only this game has"], b, "en", "it")
    second = game_profile("game-two")
    b, server = local(lambda t, o: "IT " + t)
    second.translate_texts(["options", "back", "new game"], b, "en", "it")
    check("shared memory: short texts already translated for another game are not retranslated (sentences are)",
              [t for t, _ in server.requests] == ["new game"] and second.memory["options"] == "IT options")
    first.memory["options"] = "opzioni"  # as with 'Fix translations'
    first._save_memory()
    first = game_profile("game-one")
    b, server = local(lambda t, o: "IT " + t)
    first.translate_texts(["options"], b, "en", "it")
    third = game_profile("game-three")
    b, server = local(lambda t, o: "IT " + t)
    third.translate_texts(["options"], b, "en", "it")
    check("hand fix of a short text: it goes into the shared memory and the next games use it",
              third.memory["options"] == "opzioni" and not server.requests)

    # --- 4. understandable errors
    for name, error, word in (("missing model (404)", http_error(404, b'{"error":"model not found"}'),
                                  "is not downloaded"),
                                 ("insufficient memory", http_error(500, b'{"error":"requires more system memory"}'),
                                  "Insufficient memory")):
        b, server = local(lambda t, o: "x", error)
        try:
            b.translate_lines(["Start"], "en", "it")
            message = ""
        except backend.BackendError as e:
            message = str(e)
        check("error '%s' explained" % name, word in message)

    # --- 5. Stop halfway: lines already translated saved, server closed
    tally = [0]

    def stop_at_third(text, options):
        tally[0] += 1
        if tally[0] == 3:
            interruption.request_stop()
        return "IT " + text
    b, server = local(stop_at_third)
    p.memory = {}
    try:
        p.translate_texts(["uno", "due", "tre", "quattro", "cinque"], b, "en", "it")
        stopped = False
    except interruption.Interrupted:
        stopped = True
    interruption.reset()
    check("Stop halfway: it stops, the lines already translated stay, the graphics card is freed",
              stopped and set(p.memory) == {"uno", "due", "tre"} and server.unloaded)

    # --- 5b. server started by the translator itself: close() shuts it down
    b, server = local(lambda t, o: "IT " + t)
    b._owned = True
    b.translate_lines(["Start"], "en", "it")
    b.close()
    check("close(): with the server started by PatchSmith, model unloaded and server shut down",
              server.unloaded and server.closed and b._server is None)

    # --- 6. estimate from the measured speed
    b, server = local(lambda t, o: "IT " + t)
    before = b.estimate([40] * 100)  # pace of the trials (0.25 s per text for the 4B) + 30 s of startup
    b.translate_lines(["Start"] * 12, "en", "it")  # fake server: instant
    check("estimate: before the trials about one minute for 100 texts with the 4B, then the pace measured "
              "on this PC", 45 <= before <= 65 and b.estimate([40] * 100) < 5)
    check("prompt: TranslateGemma's official format with the context 'video game, informal you'",
              "video game" in server.requests[0][1]["messages"][0]["content"]
              and server.requests[0][1]["messages"][0]["content"].endswith("\n\n\nStart"))

    # --- 7. simulated Ollama: startup, environment, closing, server that does not start
    os.environ["OLLAMA_ORIGINS"] = r"C:\do\not\use"  # the user's configuration: it must not reach the server
    os.environ["LLAMA_ARG_CACHE_RAM"] = "8192"
    os.makedirs(ollama.folder(), exist_ok=True)
    log_file = os.path.join(ollama.folder(), "server.log")
    for path in (log_file, log_file + ".1"):  # as the versions up to 0.19.0 left them
        with open(path, "w", encoding="utf-8") as f:
            f.write("an old line\n" * 600000 + "the last line\n")
    environment = os.path.join(base, "environment.json")
    os.environ["PATCHSMITH_FAKE_ENVIRONMENT"] = environment
    command = [sys.executable, "-I", os.path.join(HERE, "fake_ollama.py")]
    server = ollama.Server(silent, command=command, startup_wait=20)
    server.launch()
    version = server.call("/api/version")
    translated = [backend.Local(k, log=silent, server=server).translate_lines([t], "en", "it", [context])[0]
                  for k, t, context in (("4b", "Start game", None), ("1.8b", "Start", None),
                                        ("7b", "Quit", {"key": "menuQuit"}))]
    env = json.load(open(environment, encoding="utf-8"))
    pid = server.process.pid
    size = os.path.getsize(log_file)
    server.close()
    with open(log_file, encoding="utf-8") as f:
        lines = f.read().splitlines()
    check("the log on disk does not grow without end: of a large one the last part stays (%d bytes)" % size,
              size < 2 ** 21 and {"an old line", "the last line"} <= set(lines) and lines[0] == "an old line"
              and sorted(n for n in os.listdir(ollama.folder()) if n.startswith("server.log")) == ["server.log"])
    import subprocess
    alive = str(pid).encode() in subprocess.run(["tasklist", "/FI", "PID eq %d" % pid], capture_output=True).stdout
    check("simulated Ollama: startup, translation, closing of the process",
              version.get("version") == "0.40.4" and not alive
              and translated == ["IT: Start game", "IT: Start", "IT: Quit"])
    check("server environment: models in PatchSmith's folder, its own port, none of the user's variables",
              env.get("OLLAMA_MODELS") == ollama.models_folder() and env.get("OLLAMA_NO_CLOUD") == "1"
              and env.get("OLLAMA_HOST", "").startswith("127.0.0.1:114") and "OLLAMA_ORIGINS" not in env
              and r"C:\do\not\use" not in env.values())
    check("the server does not keep the requests already answered in memory", env.get("LLAMA_ARG_CACHE_RAM") == "0")
    del os.environ["OLLAMA_ORIGINS"], os.environ["LLAMA_ARG_CACHE_RAM"]
    blocked = os.path.join(base, "ollama.exe")
    with open(blocked, "w") as f:
        f.write("not a program")
    try:
        ollama.Server(silent, command=[blocked]).launch()
        message = ""
    except ollama.LocalError as e:
        message = str(e)
    check("Windows or the antivirus does not let it start: the error says so (%s)" % message,
              "antivirus" in message and "ollama.exe: " in message and "connection" not in message)
    os.environ["PATCHSMITH_FAKE_DIE"] = "1"
    try:
        ollama.Server(silent, command=command, startup_wait=20).launch()
        message = ""
    except ollama.LocalError as e:
        message = str(e)
    del os.environ["PATCHSMITH_FAKE_DIE"]
    check("server that does not start: error with the last lines of its log",
              "didn't start" in message and "simulated error" in message)

    # the graphics cards Ollama says it found at startup (lines written by the real 0.40.4): in the log on disk
    def card_line(message, library, name, description, extra=""):
        return ('time=2026-12-28T12:36:18.700+01:00 level=INFO source=types.go:32 msg="%s" id=0 filter_id=0 library=%s '
                'compute=8.6 name=%s description="%s" libdirs=ollama,x driver=13.5 pci_id=0000:01:00.0 %s'
                % (message, library, name, description, extra))
    cards_file = os.path.join(base, "cards.txt")
    dropped = "dropping integrated GPU; to enable, set OLLAMA_IGPU_ENABLE=1"
    startups = {
        "NVIDIA": [card_line("inference compute", "CUDA", "CUDA0", "NVIDIA GeForce RTX 3060 Ti",
                             'type=discrete total="8.0 GiB" available="7.0 GiB"')],
        "AMD": [card_line(dropped, "Vulkan", "Vulkan1", "AMD Radeon(TM) Graphics"),
                card_line("inference compute", "Vulkan", "Vulkan0", "AMD Radeon RX 7800 XT",
                          'type=discrete total="16.0 GiB" available="15.1 GiB"')],
        "none": ['time=2026-12-28T12:36:18.700+01:00 level=INFO source=types.go:60 msg="inference compute" id=cpu '
                 'library=cpu compute="" name=cpu description=cpu libdirs=ollama driver="" pci_id="" type="" '
                 'total="31.9 GiB" available="20.0 GiB"'],
    }
    seen = {}
    os.environ["PATCHSMITH_FAKE_LOG"] = cards_file
    for name, startup in startups.items():
        with open(cards_file, "w", encoding="utf-8") as f:
            f.write("\n".join(["time=2026 level=INFO msg=\"Listening on 127.0.0.1:11434 (version 0.40.4)\""] + startup))
        lines = []
        server = ollama.Server(silent, command=command, startup_wait=20)
        try:
            backend.Local("4b", log=lines.append, server=server).translate_lines(["Start game"], "en", "it")
        finally:
            server.close()
        seen[name] = [x for x in lines if "Graphics cards seen" in x]
    del os.environ["PATCHSMITH_FAKE_LOG"]
    check("graphics cards and library reported by Ollama: in the log on disk only, of this startup only (%s)" % seen,
              [x[0].split(": ", 1)[1] for x in seen.values()]
              == ["NVIDIA GeForce RTX 3060 Ti (CUDA, 8.0 GiB)",
                  "AMD Radeon(TM) Graphics (Vulkan, built into the processor: not used), "
                  "AMD Radeon RX 7800 XT (Vulkan, 16.0 GiB)", "none"]
              and all(len(x) == 1 and x[0].startswith(DETAIL) for x in seen.values()))
    messages = set()
    for body in (b"CUDA error: out of date", b"vulkan: device lost", b"ROCm error"):
        b, server = local(None, error=http_error(500, body))
        try:
            b.translate_lines(["Start game"], "en", "it")
        except backend.BackendError as e:
            messages.add(str(e))
    check("error of the graphics card: the same words whatever its make",
              messages == {"Graphics card error: update the graphics card driver and try again."})
    b, server = local(lambda t, o: "Inizia")
    real_call, lines = server.call, []
    server.call = lambda path, data=None, timeout=180: {"models": [{"name": b.model, "size": 100, "size_vram": 0}]} \
        if path == "/api/ps" else real_call(path, data, timeout)
    b.log = lines.append
    b.translate_lines(["Start game"], "en", "it")
    check("only the processor: warning in the window, without naming a make", any(
        "check the graphics card driver" in x and not x.startswith(DETAIL) for x in lines)
        and not any("NVIDIA" in x for x in lines))

    # Stop while the server is starting: the process just launched does not stay running
    import threading
    started_pids = []
    real_bind = ollama._bind_to_job
    ollama._bind_to_job = lambda pid: started_pids.append(pid) or real_bind(pid)
    os.environ["PATCHSMITH_FAKE_SLOW"] = "8"
    threading.Timer(1.0, interruption.request_stop).start()
    try:
        with ollama.Server(silent, command=command, startup_wait=20):
            pass
        stopped = False
    except interruption.Interrupted:
        stopped = True
    interruption.reset()
    del os.environ["PATCHSMITH_FAKE_SLOW"]
    ollama._bind_to_job = real_bind
    alive = bool(started_pids) and str(started_pids[0]).encode() in subprocess.run(
        ["tasklist", "/FI", "PID eq %d" % started_pids[0]], capture_output=True).stdout
    check("Stop while the server is starting: no server left running", stopped and started_pids and not alive)

    # a port already used by another program (even listening on 0.0.0.0) is not chosen
    import socket
    occupier = socket.socket()
    occupier.bind(("0.0.0.0", 0))
    occupier.listen(1)
    other_port = occupier.getsockname()[1]
    busy = ollama._port_busy(other_port)
    occupier.close()
    check("port used by another program recognized", busy and not ollama._port_busy(other_port))

    # --- 8. installation: zip with dangerous paths rejected, status without installation
    dangerous = os.path.join(base, "dangerous.zip")
    with zipfile.ZipFile(dangerous, "w") as z:
        z.writestr("../outside.txt", "x")
    try:
        ollama._extract(dangerous, os.path.join(base, "extracted"))
        was_refused = False
    except ollama.LocalError:
        was_refused = True
    check("installation: zip with paths outside the folder rejected, nothing extracted",
              was_refused and not os.path.exists(os.path.join(base, "outside.txt"))
              and not os.path.exists(os.path.join(base, "extracted")))
    # damaged installation (ollama.exe removed, e.g. by the antivirus): reinstalling replaces it
    good = os.path.join(base, "good.zip")
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("ollama.exe", "new")
        z.writestr("lib/ollama/x.dll", "x")
    corrupted = os.path.join(base, "version")
    os.makedirs(os.path.join(corrupted, "lib", "ollama"))
    open(os.path.join(corrupted, "lib", "ollama", "old.dll"), "w").close()
    ollama._extract(good, corrupted)
    check("damaged installation: the folder is rebuilt from scratch",
              open(os.path.join(corrupted, "ollama.exe")).read() == "new"
              and not os.path.exists(os.path.join(corrupted, "lib", "ollama", "old.dll"))
              and not os.path.exists(corrupted + ".tmp"))

    # Ollama download: Stop or a dropped network do not throw away the part already downloaded, it resumes with Range
    content = bytes(range(256)) * 12  # 3072 bytes instead of 1.47 GB
    requests = []

    class Response:
        def __init__(self, data, state, break_after=None):
            self.data, self.status, self.break_at, self.read_items = data, state, break_after, 0

        def read(self, n):
            if self.break_at is not None and self.read_items >= self.break_at:
                raise ConnectionResetError("network dropped")
            block = self.data[self.read_items:self.read_items + min(n, 1024)]
            self.read_items += len(block)
            return block

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def fake_urlopen(req, timeout=None, context=None):
        byte_range = req.get_header("Range")
        requests.append(byte_range)
        if byte_range:
            start = int(byte_range.split("=")[1].rstrip("-"))
            return Response(content[start:], 206)
        return Response(content, 200, break_after=1024)
    originals = (ollama.ZIP_SIZE, ollama.urllib.request.urlopen)
    ollama.ZIP_SIZE, ollama.urllib.request.urlopen = len(content), fake_urlopen
    partial = os.path.join(base, "ollama.zip.scaricamento")
    try:
        try:
            ollama._download_zip(partial, silent)
        except ConnectionResetError:
            pass
        half = os.path.getsize(partial)
        ollama._download_zip(partial, silent)
    finally:
        ollama.ZIP_SIZE, ollama.urllib.request.urlopen = originals
    check("interrupted download: the part stays and it resumes from there (Range), identical final file",
              half == 1024 and requests == [None, "bytes=1024-"] and open(partial, "rb").read() == content)
    check("status without installation: 'not installed' and description of the downloads with source and size",
              ollama.state() == "not installed" and any("github.com" in r for r in ollama.download_description(["1.8b"]))
              and any("tencent/Hy-MT3-1.8B-GGUF" in r and "1.4 GB" in r and "huggingface.co (Apache 2.0" in r
                      for r in ollama.download_description(["1.8b"])))
    try:
        backend.Local("4b", log=silent).translate_lines(["Start"], "en", "it")
        message = ""
    except backend.BackendError as e:
        message = str(e)
    check("local translator not installed: message with what to do", "Install" in message)
    try:
        backend.create_backend("local", silent)
        message, code, command = "", None, ""
    except backend.BackendError as e:
        message, code, command = str(e), e.code, e.command or ""
    check("create_backend('local') without installation: error right away (before touching the game), the message "
              "talks about the button (no commands), the command is separate for the command line",
              "Install" in message and "smith.py" not in message and code == "TRANSLATOR_MISSING"
              and "smith.py local --install" in command)
    # installed, but the chosen model (12B) is not downloaded: the one present (4B) is used
    os.makedirs(os.path.join(ollama.folder(), ollama.VERSION))
    open(ollama.program(), "w").close()
    manifest = os.path.join(ollama.models_folder(), "manifests", "registry.ollama.ai", "library", "translategemma")
    os.makedirs(manifest)
    open(os.path.join(manifest, ollama.MODELS["4b"]["name"].split(":")[1]), "w").close()
    json.dump({"local_model": "12b"}, open(os.path.join(project.PROJECT_FOLDER, "settings.json"), "w"))
    lines = []
    chosen = backend.create_backend("local", lines.append)
    check("chosen model not downloaded: the downloaded one is used, and this is said",
              chosen.key == "4b" and any("is not downloaded" in r for r in lines))

    test_models(base)
    test_recovery(base)
    test_memory(base)
    test_quality_offer(base)
    test_apply(base)
    test_limited_redos(base)
    test_shared_installation(base)

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


def profile_of(base, name, **other):
    """A test game profile (game in the base folder, English -> Italian), with the given extra fields."""
    path = os.path.join(base, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict({"name": name, "game_folder": base, "source_language": "en", "target_language": "it",
                        "file": []}, **other), f)
    return path


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


class ServerWithPrompt(FakeServer):
    """Like FakeServer, but remembers the prompt and the model of each request (the answer can depend on them)."""

    def __init__(self, translate):
        FakeServer.__init__(self, lambda t, o: translate(t, o, self.prompt, self.model))
        self.prompt, self.model, self.models = "", None, []

    def call(self, path, data=None, timeout=180):
        if fake_ollama.request_prompt(data or {}):
            self.prompt, self.model = fake_ollama.request_prompt(data), data["model"]
            self.models.append(data["model"])
        return FakeServer.call(self, path, data, timeout)


def test_recovery(base):
    """Texts rejected by the checks: new rounds right away (separate sentences, new seeds, the other model),
    problemi.json and different seeds at each run (before, the same question was repeated with 42, 7, 11 and the
    answer was the same)."""
    from patchsmith import auto as automatic, outcome

    # 9a. the translator gets it wrong with the seeds of the first round (42, 7, 11) and answers well with the others
    seen = []

    def fixed_seeds(text, options):
        seen.append(options["seed"])
        return text if options["seed"] in (42, 7, 11) else "IT " + text
    p = Project(profile_of(base, "recovery"), silent)
    b, server = local(fixed_seeds)
    failed = p.translate_texts(["Open the door to the castle"], b, "en", "it")
    check("rejected with the first round's seeds (42, 7, 11): translated in the same run, with a new seed",
              failed == 0 and p.memory.get("Open the door to the castle") == "IT Open the door to the castle"
              and seen[:3] == [42, 7, 11] and len(seen) == 4 and seen[3] not in (42, 7, 11) and not p.problems())

    # 9b. a text always rejected: problemi.json, not in the translation memory; the second run uses all new seeds
    text = "Close the window of the house"
    p = Project(profile_of(base, "always-rejected"), silent)
    b, server = local(lambda t, o: t)
    failed = p.translate_texts([text], b, "en", "it")
    first_seeds = [d["options"]["seed"] for _, d in server.requests]
    problems = p.problems()
    check("text always rejected: in problemi.json with the reason and the passes made, not in memory",
              failed == 1 and text not in p.memory and os.path.exists(p.problems_path)
              and problems.get(text, {}).get("where") == "translation" and "not translated" in problems[text]["reason"]
              and problems[text]["attempts"] == 2 and p.last_failed == [text])
    e = outcome.Outcome("PARTIAL", engine="web", written=True, translated_items=3, remaining=1,
                        remaining_examples=[text], extra=automatic._extra_attempts(p))
    log_file = []
    automatic._after_attempts({"outcome": e}, log_file.append)
    window = outcome.window(e)["text"]
    check("final message: no 'relaunch'; it says what it already tried on its own and names 'Fix translations'",
              "Fix translations" in " ".join(log_file) and "retried automatically" in window
              and "Show remaining" in window and "relaunch" not in (" ".join(log_file) + window).lower())
    p = Project(profile_of(base, "always-rejected"), silent)
    b, server = local(lambda t, o: t)
    p.translate_texts([text], b, "en", "it")
    second_seeds = [d["options"]["seed"] for _, d in server.requests]
    check("second run: seeds all different from those of the first (request log), passes recorded",
              len(second_seeds) == 6 and not set(first_seeds) & set(second_seeds)
              and p.problems()[text]["attempts"] == 4)
    check("seeds: the same for the same text and attempt (also in another run), never 42, 7, 11",
              backend.seed_for(text, 3) == backend.seed_for(text, 3) != backend.seed_for(text, 4)
              and all(backend.seed_for("x%d" % i, i) >= 100 for i in range(200)))

    # 9c. the same with the real simulated Ollama (HTTP), which gets it wrong with seeds 42, 7, 11 and logs the requests
    requests_log = os.path.join(base, "ollama-requests.jsonl")
    command = [sys.executable, "-I", os.path.join(HERE, "fake_ollama.py")]
    os.environ["PATCHSMITH_FAKE_WRONG_SEEDS"] = "42,7,11"
    os.environ["PATCHSMITH_FAKE_REQUESTS"] = requests_log
    try:
        server = ollama.Server(silent, command=command, startup_wait=20)
        server.launch()
        try:
            p = Project(profile_of(base, "fake-ollama"), silent)
            p.translate_texts(["Find the key in the old house"], backend.Local("4b", log=silent, server=server),
                            "en", "it")
        finally:
            server.close()
    finally:
        del os.environ["PATCHSMITH_FAKE_WRONG_SEEDS"], os.environ["PATCHSMITH_FAKE_REQUESTS"]
    with open(requests_log, encoding="utf-8") as f:
        seeds = [json.loads(r)["seed"] for r in f]
    check("simulated Ollama that gets it wrong with 42, 7, 11: translated in the same run with a new seed (from its "
              "request log)",
              p.memory.get("Find the key in the old house") == "IT: Find the key in the old house"
              and seeds[:3] == [42, 7, 11] and len(seeds) == 4 and seeds[3] not in (42, 7, 11))

    # 9d. rejected by the Fast model in the new rounds too: Quality is NOT loaded on its own, even if present
    twelve = ollama.MODELS["12b"]["name"]
    manifest = os.path.join(ollama.models_folder(), "manifests", "registry.ollama.ai", "library",
                             "translategemma", twelve.split(":")[1])
    os.makedirs(os.path.dirname(manifest), exist_ok=True)
    open(manifest, "w").close()
    try:
        server = ServerWithPrompt(lambda t, o, prompt, model: ("IT " + t) if model == twelve else t)
        p = Project(profile_of(base, "other-model"), silent)
        p.translate_texts(["Talk to the guard at the gate"], backend.Local("4b", log=silent, server=server),
                        "en", "it")
        check("rejected by the Fast model in the new rounds too: the chosen model stays (no 12B loaded on its "
                  "own), the text goes among the problems",
                  "Talk to the guard at the gate" not in p.memory and twelve not in server.models
                  and "Talk to the guard at the gate" in p.problems())
    finally:
        os.remove(manifest)


def test_models(base):
    """The models of Hy-MT3: their requests, the file Ollama leaves when one is complete, the former ones."""
    b, server = local(lambda t, o: "Esci" if t == "Quit" else "IT " + t, key="7b")
    outcome = b.translate_lines(["Start game", "Quit", "Credits", "The {old} mine"], "en", "pt-BR", [
        {"key": "menuStart", "references": {"fr": "Commencer"}}, {"glossary": {"Quit": "Esci", "game": "jogo"}},
        {"width": 9, "do_not_use": "\u00e3"}, {"width": 20, "sentence": True, "glossary": {"mine": "IT"}}])
    prompts = {t: d for t, d in server.requests}
    plain, prompt = prompts["Start game"], {t: d["prompt"] for t, d in server.requests}
    check("Hy-MT3: the prompt of its authors, as it is, with the marks of the model and its parameters; no hints",
          outcome[0] == "IT Start game" and "messages" not in plain and plain["raw"] is True
          and plain["prompt"] == "<|startoftext|>Translate the following text into Brazilian Portuguese. Note that you "
          "should only output the translated result without any additional explanation:\n\nStart game<|extra_0|>"
          and [plain["options"][k] for k in ("temperature", "seed", "top_k", "top_p", "repeat_penalty", "num_ctx")]
          == [0.0, 42, 20, 0.6, 1.05, 2048] and plain["model"] == "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M")
    check("Hy-MT3: the terms of the glossary before the text, the length and the letters of the font as tasks",
          outcome[1] == "Esci" and prompt["Quit"].startswith(
              "<|startoftext|>Reference the following translations:\nQuit translates to Esci\ngame translates to jogo\n\n"
              "Translate the following text into") and prompt["Credits"].startswith(
              "<|startoftext|>[Source Text]\nCredits\n\n[Translation Tasks]\n1. The translation must be at most 9 ")
          and "\n2. The game's font cannot draw these characters, so do not use them: \u00e3\n3. Translate the [Source Text] "
          "into Brazilian Portuguese." in prompt["Credits"] and "mine translates to IT" in prompt["The {old} mine"]
          and "at most 20 characters long: say the same thing in fewer words" in prompt["The {old} mine"])
    b, server = local(lambda t, o: "Inizia<\uff5chy_place\u2581holder\u2581no\u25812\uff5c>", key="1.8b")
    done = b.translate_lines(["Start"], "en", "it")
    check("Hy-MT3 1.8B: its own marks, and one left in the answer is taken away", done == ["Inizia"]
          and server.requests[0][1]["prompt"].startswith("<\uff5chy_begin\u2581of\u2581sentence\uff5c><\uff5chy_User"))
    answers = {42: "Infliggi 5 danni", 7: "[Testo di origine] Infliggi 50 danni", 11: "Infliggi 50 danni"}
    b, server = local(lambda t, o: answers[o["seed"]], key="7b")
    check("Hy-MT3: wrong number, then a title of the request copied: asked again, always with the same prompt",
          b.translate_lines(["Deal 50 damage"], "en", "it", [{"width": 40}]) == ["Infliggi 50 danni"]
          and [d["options"]["seed"] for _, d in server.requests] == [42, 7, 11]
          and len({d["prompt"] for _, d in server.requests}) == 1)
    b, server = local(lambda t, o: "Contro nemici [[0]]>In fiamme[[1]]", key="1.8b")
    check("Hy-MT3: a sign added after a code is taken away", b.translate_lines(["Against [[0]]Burning[[1]] foes"], "en", "it")
          == ["Contro nemici [[0]]In fiamme[[1]]"])
    b, server = local(lambda t, o: "[Opzioni di gioco] Nuova", key="1.8b")
    check("...but brackets of the original stay", b.translate_lines(["[Game options] New"], "en", "it")
          == ["[Opzioni di gioco] Nuova"])
    short = {"[Go Back]": "[Torna indietro]", "[Hold E] Open the door": "[Tieni premuto E] Apri la porta",
             "\u3010\u7dca\u6025\u3011\u958b\u59cb": "[Missione urgente] Inizio"}
    kept = {}
    for key in ("12b", "7b"):
        for context in (None, {"width": 40}):
            b, server = local(lambda t, o: short[t], key=key)
            kept[key, bool(context)] = [b.translate_lines([t], "ja" if t > "z" else "en", "it", [context])
                                        for t in short]
    check("...also when those of the original are shorter or Japanese, with every model (%s)" % kept,
          all(x == [[t] for t in short.values()] for x in kept.values()))

    real, ollama.folder = ollama.folder, lambda: os.path.join(base, "models-080")
    try:
        path = ollama._manifest("7b", ollama.models_folder())
        before = ollama.model_present("7b"), ollama.in_use("12b"), ollama.in_use("4b"), ollama.offered()
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"layers": [
                {"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:11"},
                {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:%s00" %
                 ollama.MODELS["7b"]["weights"]}]}, f)
        check("Hy-MT3: downloaded when Ollama's file is there (%s), with the hash of the model" %
              os.path.relpath(path, ollama.models_folder()),
              before[0] is False and ollama.model_present("7b") and not ollama.model_present("1.8b")
              and path.endswith(os.path.join("manifests", "hf.co", "tencent", "Hy-MT3-7B-GGUF", "Q4_K_M"))
              and ollama._weights("7b").startswith(ollama.MODELS["7b"]["weights"]) and ollama._weights("1.8b") == "")
        check("a former model saved in the settings but not downloaded: the one that took its place; not in the menu",
              before[1:] == ("7b", "1.8b", ["1.8b", "7b"]) and ollama.in_use("none") == "none")
        former = ollama._manifest("12b", ollama.models_folder())
        os.makedirs(os.path.dirname(former))
        open(former, "w").close()
        check("...and downloaded: it stays the chosen one and it is in the menu; alone, the new one comes first",
              ollama.in_use("12b") == "12b" and ollama.offered() == ["1.8b", "7b", "12b"]
              and ollama.quality_model() == "7b" and ollama.default_model() == "7b"
              and former.endswith(os.path.join("registry.ollama.ai", "library", "translategemma", "12b-it-q4_K_M")))
        os.remove(path)
        check("...without the new one, the former is used", ollama.quality_model() == ollama.default_model() == "12b")
    finally:
        ollama.folder = real


def test_quality_offer(base):
    """The translations of the Fast model are noted: with Quality chosen, the outcome offers to redo only those."""
    from patchsmith import auto as automatic, corrections, outcome, shared_translation
    slow_one = ollama.MODELS["7b"]["name"]
    texts = ["Open the old door number %s" % n for n in ("one", "two", "three", "four", "five", "six", "seven", "eight",
                                                        "nine", "ten", "eleven", "twelve")]
    server = ServerWithPrompt(lambda t, o, prompt, model: ("Quality: " if model == slow_one else "Fast: ") + t)
    path = profile_of(base, "quality-offer")
    real = ollama.model_present, ollama.expected_seconds
    ollama.model_present, ollama.expected_seconds = lambda key: True, lambda *a, **k: 240
    try:
        p = Project(path, silent)
        p.translate_texts(texts[:11], backend.Local("1.8b", log=silent, server=server), "en", "it")
        p = Project(path, silent)
        p.translate_texts(texts, backend.Local("7b", log=silent, server=server), "en", "it")
        p = Project(path, silent)
        fast = p.fast_texts()
        p.memory[texts[0]] = "Corrected by hand"
        p._save_memory()
        check("Fast model's translations: noted, not the ones of Quality nor those fixed by hand",
              sorted(fast) == sorted(texts[:11]) and sorted(Project(path, silent).fast_texts()) == sorted(texts[1:11]))
        notes = shared_translation._path(p.profile, False, shared_translation.FROM_SHARED)
        with open(notes, "w", encoding="utf-8") as f:
            json.dump({texts[1]: {"value": p.memory[texts[1]]}}, f)
        check("Fast model's translations: not the ones that a shared translation replaced",
              sorted(Project(path, silent).fast_texts()) == sorted(texts[2:11]))
        os.remove(notes)
        e = outcome.Outcome("OK", written=True)
        asked, ollama.expected_seconds = [], lambda key, *a, **k: asked.append(key) or 240
        automatic.offer_quality(path, outcome.Outcome("OK", written=True), model="12b")
        automatic.offer_quality(path, e)
        check("the time is the one of the Quality model that will redo them (%s)" % asked, asked == ["12b", "7b"])
        w = outcome.window(e, "translate")
        check("Quality chosen on a game done with Fast: how many texts, the time and the button",
              ("Redo with Quality", "quality") in w["buttons"] and "10 texts of this game" in w["text"]
              and "4 minutes" in w["text"])
        r = corrections.retranslate(path, None, backend.Local("7b", log=silent, server=server), silent, for_fast=True)
        p = Project(path, silent)
        e = outcome.Outcome("OK", written=True)
        automatic.offer_quality(path, e)
        check("...only those are redone, the fix stays, and it is not offered again",
              r["texts"] == 10 and all(p.memory[t].startswith("Quality: ") for t in texts[1:])
              and p.memory[texts[0]] == "Corrected by hand" and not p.fast_texts() and not e.actions)
    finally:
        ollama.model_present, ollama.expected_seconds = real


def test_memory(base):
    """Game names protected, shared translation memory with the source, saved translations redone if they are wrong."""
    from patchsmith import names

    # 10a. game names: Unity's app.info and the version information of an executable
    game = os.path.join(base, "game-names")
    os.makedirs(os.path.join(game, "Game_Data"))
    open(os.path.join(game, "Game_Data", "globalgamemanagers"), "wb").write(b"x")
    with open(os.path.join(game, "Game_Data", "app.info"), "w", encoding="utf-8") as f:
        f.write("Cup Dog Games\nRubinite")
    found = names.names_of_game(game)
    info = names.exe_version(sys.executable)
    check("game names: company and product from app.info; CompanyName from the version information of an executable",
              found[:2] == ["Cup Dog Games", "Rubinite"] and info.get("CompanyName") == "Python Software Foundation")
    check("names: also without the company form ('LLC'); generic names and short acronyms discarded",
              names._variants("Cup Dog Games LLC") == ["Cup Dog Games LLC", "Cup Dog Games"]
              and names._variants("DefaultCompany") == [] and names._variants("GM") == []
              # several forms in a row; generic names also with the final period, and utility programs next to the game
              and names._variants("SQUARE ENIX CO., LTD.") == ["SQUARE ENIX CO., LTD", "SQUARE ENIX"]
              and names._variants("Epic Games, Inc.") == [] and names._variants("Microsoft Game Launch Helper") == [])
    shared = project.shared_path("en", "it")
    old_folder = read_json(shared) if os.path.exists(shared) else {}
    old_folder.update({"Cup Dog Games": "Giochi di cani da coppa", "Deal 5 damage": "Infliggi 50 danni",
                    "Load game": "Carica partita"})  # entries from a previous version, without a source
    write_json(shared, old_folder)
    b, server = local(lambda t, o: t.replace("Cup Dog Games", "Giochi di cani da coppa").replace("Made by",
                                                                                                   "Fatto da"))
    p = Project(profile_of(base, "rubinite", game_folder=game, do_not_translate=found), silent)
    p.translate_texts(["Cup Dog Games", "Made by Cup Dog Games"], b, "en", "it")
    to_ask = [t for t, _ in server.requests]
    check("app.info with 'Cup Dog Games': the translation is the same as the original (no request; the old shared "
              "memory entry 'Giochi di cani da coppa' does not count), the name stays inside sentences too",
              p.memory.get("Cup Dog Games") == "Cup Dog Games" and to_ask == ["Made by [[0]]"]
              and p.memory.get("Made by Cup Dog Games") == "Fatto da Cup Dog Games")
    check("one-word name that is also in lowercase in the texts ('Control'): it is a word, it is translated",
              Project(profile_of(base, "word", do_not_translate=["Control"]), silent).active_names(
                  ["Control", "Hold control to run"]) == ()
              and Project(profile_of(base, "name", do_not_translate=["Rubinite"]), silent).active_names(
                  ["Welcome to Rubinite"]) == ("Rubinite",))

    # 10b. shared translation memory: only the texts translated now go in, with their source; old entries without a
    # source that do not pass the checks are skipped (and replaced)
    path = profile_of(base, "shared-a")
    write_json(project.memory_path({"name": "shared-a", "target_language": "it"}),
                {"Save game": "Salva partita"})  # old entry of the game
    p = Project(path, silent)
    b, server = local(lambda t, o: {"Deal 5 damage": "Infliggi 5 danni", "New quest": "Nuova missione"}.get(
        t, "IT " + t))
    p.translate_texts(["Deal 5 damage", "Load game", "New quest", "Save game"], b, "en", "it")
    after = read_json(shared)
    origin = read_json(project.shared_origin_path("en", "it"))
    check("shared memory: old entry with the wrong numbers skipped and replaced (with the origin: "
              "translator, model, version); good old entry used",
              [t for t, _ in server.requests] == ["Deal 5 damage", "New quest"]
              and p.memory["Load game"] == "Carica partita" and after["Deal 5 damage"] == "Infliggi 5 danni"
              and origin["Deal 5 damage"]["backend"] == "local" and "4b" in origin["Deal 5 damage"]["model"]
              and origin["Deal 5 damage"]["version"])
    check("shared memory: the old entries of the game's memory do not go in (only those translated now)",
              "Save game" not in after and after.get("New quest") == "Nuova missione")
    p.memory["New quest"] = "Missione nuova"  # as with 'Fix translations'
    p._save_memory()
    p = Project(path, silent)
    b, server = local(lambda t, o: "IT " + t)
    p.translate_texts(["New quest"], b, "en", "it")
    after, origin = read_json(shared), read_json(project.shared_origin_path("en", "it"))
    check("hand fix: it goes into the shared memory (origin 'by hand'); .automatiche.json keeps the "
              "machine translation, so the fix is always recognized",
              after["New quest"] == "Missione nuova" and origin["New quest"].get("by_hand")
              and read_json(p._machine_path())["New quest"] == "Nuova missione"
              and p.memory["New quest"] == "Missione nuova" and not server.requests)

    # 10c. saved translations redone: only the machine translations that do not pass the current checks
    name = "revalidated"
    path = profile_of(base, name)
    saved_count = {"Collect 5 coins": "Raccogli 50 monete", "Find 3 gems": "Trova 30 gemme",
               "Open the chest of the house": "Abre el cofre de la casa y el mapa"}
    write_json(project.memory_path({"name": name, "target_language": "it"}), saved_count)
    write_json(project.memory_path({"name": name, "target_language": "it"})[:-5] + ".automatiche.json",
                dict(saved_count, **{"Find 3 gems": "Trova 3 gemme"}))  # 'Trova 30 gemme' is a fix made by hand
    p = Project(path, silent)
    b, server = local(lambda t, o: {"Collect 5 coins": "Raccogli 5 monete"}.get(t, t))
    p.translate_texts(list(saved_count), b, "en", "it")
    to_ask = {t for t, _ in server.requests}
    problem = p.problems().get("Open the chest of the house", {})
    check("machine translation with the wrong numbers: redone; hand fix: not touched",
              p.memory["Collect 5 coins"] == "Raccogli 5 monete" and "Find 3 gems" not in to_ask
              and p.memory["Find 3 gems"] == "Trova 30 gemme" and p.redone == 1)
    check("machine translation in another language: if redoing it fails the previous one stays, recorded",
              p.memory["Open the chest of the house"] == "Abre el cofre de la casa y el mapa"
              and problem.get("where") == "memory" and "in another language" in problem.get("reason", ""))
    p._problems["Open the chest of the house"] = dict(problem, attempts=project.MAX_ATTEMPTS)
    p._save_problems()
    p = Project(path, silent)
    b, server = local(lambda t, o: t)
    p.translate_texts(list(saved_count), b, "en", "it")
    check("after %d passes a suspicious translation is left as it is (not retranslated at every run)"
              % project.MAX_ATTEMPTS, not server.requests)
    from patchsmith import language
    check("checks: 'different line breaks' (more or fewer lines), 'line break added' for a one-line text",
              "different line breaks" in backend.translation_problems("NEW\n\nText", "NUOVO\n\n\nTesto")
              and "line break added" in backend.translation_problems("Start", "Inizia\nora")
              and not backend.translation_problems("A\nB c", "A\nB d"))
    check("language: no false alarms on 'Qui, qui!' or on English titles in quotes and tags",
              not project.entry_problems("Over here, over here!", "Qui, qui!", "it")
              and not project.entry_problems('Unlock the "Lambs to the Slaughter" Accolade',
                                             'Sblocca l\'insegna "Lambs to the Slaughter"', "it")
              and not project.entry_problems('Use <sprite="Crystal Shard" name="Crystal Shard"> to gain power',
                                             'Usa <sprite="Crystal Shard" name="Crystal Shard"> per avere potere',
                                             "it")
              and language.obvious_language("Open the door of the castle", "it") == "en")


def test_apply(base):
    """Translations that cannot be written to the game: in problemi.json; the machine translations are redone right away
    with the right instruction, those fixed by hand stay."""
    from patchsmith import auto as automatic
    game = os.path.join(base, "game-lines")
    os.makedirs(game)
    with open(os.path.join(game, "english.txt"), "w", encoding="utf-8", newline="") as f:
        f.write("0 Start a brand new game now\n1 Quit\n2 Options\n")  # long sentence: not in the shared memory
    name = "lines"
    path = profile_of(base, name, game_folder=game, engine="gamemaker",
                          file=[{"path": "english.txt", "format": "lines"}])
    memory = project.memory_path({"name": name, "target_language": "it"})
    saved_count = {"Start a brand new game now": "Inizia → partita", "Quit": "Esci ★", "Options": "Opzioni"}
    write_json(memory, saved_count)
    write_json(memory[:-5] + ".automatiche.json", dict(saved_count, Quit="Esci"))  # 'Esci ★' fixed by hand
    server = ServerWithPrompt(lambda t, o, prompt, model: "Inizia la partita" if "do not use them: →" in prompt
                             else "Inizia → partita")
    p = Project(path, silent)
    p.translate(backend.Local("4b", log=silent, server=server))
    with open(os.path.join(game, "english.txt"), encoding="utf-8") as f:
        written = f.read()
    problems = p.problems()
    check("machine translation with a character the font does not have: redone right away with the instruction "
              "not to use it, and written to the game",
              "0 Inizia la partita" in written and p.memory["Start a brand new game now"] == "Inizia la partita"
              and "Start a brand new game now" not in problems and len(server.requests) == 1)
    check("hand fix the game cannot show: it stays in memory and in the original in the game, recorded "
              "(reason and characters) and reported in the outcome",
              "1 Quit" in written and p.memory["Quit"] == "Esci ★"
              and problems.get("Quit", {}).get("where") == "game"
              and problems["Quit"].get("is_machine") is False and "★" in problems["Quit"]["reason"]
              and automatic._extra_attempts(p).get("hand_fixes_discarded") == 1)
    # 'Reapply' (no network): an unsuitable machine translation is recorded and redone at the next translation
    p.memory["Options"] = "Opzioni ★"
    p._save_memory()
    machine = read_json(p._machine_path())
    machine["Options"] = "Opzioni ★"
    write_json(p._machine_path(), machine)
    p = Project(path, silent)
    p.apply()
    check("reapply: unsuitable machine translation recorded with the characters not to use; it will be redone "
              "at the next translation",
              p.problems().get("Options", {}).get("is_machine") is True
              and p.problems()["Options"].get("do_not_use") == "★"
              and "Options" in p._to_redo(["Options", "Quit"], "it") and "Quit" not in p._to_redo(["Quit"], "it"))


def lines_game(base, name, lines):
    """A game with a line file ('0 text') and its game profile; returns (folder, game profile, translation memory)."""
    game = os.path.join(base, "game-" + name)
    os.makedirs(game)
    with open(os.path.join(game, "english.txt"), "w", encoding="utf-8", newline="") as f:
        f.write("".join("%d %s\n" % (i, r) for i, r in enumerate(lines)))
    path = profile_of(base, name, game_folder=game, file=[{"path": "english.txt", "format": "lines"}])
    return game, path, project.memory_path({"name": name, "target_language": "it"})


def test_limited_redos(base):
    """Saved translations redone: a redone one that is still wrong counts as an attempt (before, it was redone at every
    run, always with seeds 42, 7, 11, and writing the game removed it from problemi.json), the new rounds do not stop
    writing to the game, the shared translation memory does not take translations that fail the checks."""
    suspect = {"Open the chest of the house": "Abre el cofre de la casa y el mapa"}

    # 11a. the local translator gives it back unchanged (it passes its own checks, not the language one): new seeds at
    # every run, recorded in problemi.json, and after MAX_ATTEMPTS it is left alone
    path = profile_of(base, "redone-same")
    memory = project.memory_path({"name": "redone-same", "target_language": "it"})
    write_json(memory, suspect)
    write_json(memory[:-5] + ".automatiche.json", suspect)
    seeds = []
    for _ in range(project.MAX_ATTEMPTS + 2):
        p = Project(path, silent)
        b, server = local(lambda t, o: "Abre el cofre de la casa y el mapa")
        p.translate_texts(list(suspect), b, "en", "it")
        seeds.append([d["options"]["seed"] for _, d in server.requests])
    all_ = [s for round_ in seeds for s in round_]
    problem = p.problems().get("Open the chest of the house", {})
    check("saved translation redone the same (it fails the current checks): new seeds at every run (never 42, "
              "7, 11), recorded as suspicious, left after %d attempts" % project.MAX_ATTEMPTS,
              all_ and not set(all_) & {42, 7, 11} and len(set(all_)) == len(all_) and not seeds[-1]
              and problem.get("where") == "memory" and problem.get("attempts", 0) >= project.MAX_ATTEMPTS
              and p.redone == 0)

    # 11b. the same with a full 'Analyze and translate' (it writes to the game): the note in problemi.json stays, the
    # attempts grow and after MAX_ATTEMPTS nothing more is requested
    game, path, memory = lines_game(base, "redone-game", ["Open the chest of the house", "Quit"])
    write_json(memory, dict(suspect, Quit="Esci"))
    write_json(memory[:-5] + ".automatiche.json", dict(suspect, Quit="Esci"))
    requests, attempts = [], []
    for _ in range(5):
        p = Project(path, silent)
        b, server = local(lambda t, o: t)  # redoing it never succeeds
        p.translate(b)
        requests.append(len(server.requests))
        attempts.append(p.problems().get("Open the chest of the house", {}).get("attempts"))
    with open(os.path.join(game, "english.txt"), encoding="utf-8") as f:
        written = f.read()
    check("with writing to the game: the suspicious translation stays recorded (the attempts grow) and after %d "
              "attempts it is not redone anymore (before, it was redone at every run)" % project.MAX_ATTEMPTS,
              requests[0] > 0 and requests[-1] == 0 and attempts == sorted(attempts) and attempts[0]
              and attempts[-1] >= project.MAX_ATTEMPTS and "0 Abre el cofre de la casa y el mapa" in written)

    # 11c. an unexpected error of the translator in the new rounds: the first round's translations are written anyway
    game, path, memory = lines_game(base, "broken-run", ["Light the lamp in the tower", "Close the gate of the house"])

    def broken(text, options):
        if options["seed"] not in (42, 7, 11):
            return RuntimeError("unexpected failure")
        return text if text == "Close the gate of the house" else "IT " + text
    p = Project(path, silent)
    b, server = local(broken)
    completed = p.translate(b)
    with open(os.path.join(game, "english.txt"), encoding="utf-8") as f:
        written = f.read()
    check("unexpected error in the new rounds: the translation does not stop, the rest is written to the game and "
              "the remaining text goes into problemi.json",
              completed is False and "0 IT Light the lamp in the tower" in written
              and "1 Close the gate of the house" in written
              and p.problems().get("Close the gate of the house", {}).get("where") == "translation")

    # 11d. shared translation memory: a short text translated now that fails the current checks does not go in
    shared = project.shared_path("en", "it")
    p = Project(profile_of(base, "shared-spanish"), silent)
    b, server = local(lambda t, o: {"Open the house chest": "Abre el cofre y el mapa",
                                     "Light the torch": "Accendi la torcia"}.get(t, t))
    p.translate_texts(["Open the house chest", "Light the torch"], b, "en", "it")
    after = read_json(shared)
    check("shared memory: a new translation in another language stays in the game but does not go to the other games",
              p.memory.get("Open the house chest") == "Abre el cofre y el mapa" and "Open the house chest" not in after
              and after.get("Light the torch") == "Accendi la torcia")

    # 11f. a text that is only a game name, machine-translated: the name comes back, without requests, and then it is
    # not rechecked at every run ('not translated' does not apply to a name left as it is on purpose)
    name = "Cult Of The Lamb"
    path = profile_of(base, "name-only", do_not_translate=[name])
    memory = project.memory_path({"name": "name-only", "target_language": "it"})
    write_json(memory, {name: "Culto dell'Agnello"})
    write_json(memory[:-5] + ".automatiche.json", {name: "Culto dell'Agnello"})
    requests = []
    for _ in range(2):
        p = Project(path, silent)
        b, server = local(lambda t, o: "IT " + t)
        p.translate_texts([name], b, "en", "it")
        requests.append(len(server.requests))
    check("text that is only a game name, translated: the name comes back with no requests, not redone at every run",
              p.memory[name] == name and requests == [0, 0] and not p.problems() and not p._to_redo([name], "it"))

    # 11e. official translation copied: only for sentences (a word that is the same in two languages is normal)
    check("'copied reference' only for sentences: 'Oro' for 'Gold' (as in Spanish) is fine",
              not project.entry_problems("Gold", "Oro", "it", references=["Oro"])
              and project.entry_problems("Open the big chest now", "Abre el gran cofre ahora", "it",
                                         references=["Abre el gran cofre ahora"]) == ["copied reference"])


def test_shared_installation(base):
    """The local translator installed by another copy of PatchSmith on the same PC (remembered in %LOCALAPPDATA%) is
    used instead of downloading it again; a complete installation of the copy's own comes first."""
    saved = project.PROJECT_FOLDER, os.environ.get("LOCALAPPDATA")
    root = os.path.join(base, "shared")
    os.environ["LOCALAPPDATA"] = os.path.join(root, "localappdata")
    remembered = os.path.join(os.environ["LOCALAPPDATA"], *ollama.REMEMBERED)

    def own():
        return project.components_folder("ollama")

    def install(models=True):
        os.makedirs(os.path.join(own(), ollama.VERSION), exist_ok=True)
        open(os.path.join(own(), ollama.VERSION, "ollama.exe"), "w").close()
        if models:
            manifest = os.path.join(own(), "modelli", "manifests", "registry.ollama.ai", "library", "translategemma")
            os.makedirs(manifest, exist_ok=True)
            open(os.path.join(manifest, ollama.MODELS["4b"]["name"].split(":")[1]), "w").close()

    def remembered_folder():
        try:
            return read_json(remembered).get("folder")
        except OSError:
            return None

    try:
        project.PROJECT_FOLDER = os.path.join(root, "first")
        install()
        first = own()
        found_before = ollama.folder(), remembered_folder()
        ollama.remember()  # (what installing it and starting it do)
        check("local translator of this copy: found (just looking writes nothing), once used it is remembered for "
              "the other copies", found_before == (first, None) and remembered_folder() == first)
        project.PROJECT_FOLDER = os.path.join(root, "second")
        check("another copy without the local translator: it uses the one remembered (ready, nothing to download)",
              ollama.folder() == first and ollama.state() == "ready" and ollama.model_present("4b"))
        install(models=False)
        check("another copy with only the program: the remembered one, which has the models, comes first",
              ollama.folder() == first)
        install()
        ollama.remember()
        check("another copy with its own complete installation: its own, now remembered",
              ollama.folder() == own() and remembered_folder() == own())
        project.PROJECT_FOLDER = os.path.join(root, "third")
        os.remove(remembered)
        check("nothing remembered and nothing in this copy: a new installation goes next to this copy",
              ollama.folder() == own() and ollama.state() == "not installed")
    finally:
        project.PROJECT_FOLDER = saved[0]
        if saved[1] is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = saved[1]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
