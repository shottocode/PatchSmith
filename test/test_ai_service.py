"""Test of the translator "AI service (with your key)" (ai_service.py), with a fake service on this PC: no real calls.

Usage: python -I test/test_ai_service.py <empty_temp_folder>
- a small server speaks both protocols (OpenAI's chat, Anthropic's Messages): addresses, headers, order of the answers,
  options a model does not know, answers with something around them or cut halfway;
- the checks: codes, numbers, language; the lines that fail asked once more with the reason, then left; those refused
  by the service found without losing the others;
- the errors in plain words (key, credit, model, too many requests with Retry-After, server down), no redirect
  followed, no http except to this PC;
- the money: nothing without a yes, the question once, what is translated is not sent again, limit of a session;
- the key only in the settings: not in the log, in the messages, in the profile, in the state of the limiter;
- from the command line and with a whole game (Project): texts, codes, contexts, second translation without requests.
"""
import contextlib
import http.server
import io
import json
import os
import re
import sys
import threading
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_web_game  # noqa: E402
from test_limiter import Clock, Response, http_error  # noqa: E402
from patchsmith import (ai_service, auto as automatic, backend, checks, cli, interruption, limiter,  # noqa: E402
                        project, report, xunity_service)
from patchsmith.project import Project  # noqa: E402

OUTCOMES = []
KEY = "Test0123456789ABCdefGHI"  # invented (capital letters too: an error can repeat it in its own way)
WORDS = {"Start game": "Inizia gioco", "Options": "Opzioni", "Continue": "Continua", "Save": "Salva"}
FILLER = "la vecchia porta della torre non si apre senza una chiave che nessuno trova nella notte".split()


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def error_of(func, *args, **kw):
    """The exception raised by a function (None if there is none)."""
    try:
        func(*args, **kw)
    except (backend.BackendError, interruption.Interrupted) as e:
        return e
    return None


def italian(text):
    """An answer that passes the checks: Italian words, with the codes, the numbers and the signs of the text."""
    words = iter(FILLER * (len(text) // len(FILLER) + 1))
    return WORDS.get(text) or re.sub(r"\[\[\d+\]\]|[A-Za-z']+",
                                     lambda m: m.group() if "[" in m.group() else next(words), text)


class Service:
    """A service on this PC. answer(texts, content) -> {number: translation} or (HTTP code, body, headers) or a text."""

    def __init__(self, answer=None):
        self.answer = answer or (lambda texts, _content: {n: italian(t) for n, t in texts.items()})
        self.requests = []  # (path, headers, body)
        self.lock = threading.Lock()
        service = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _reply(self, code, body, headers=None):
                data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
                self.send_response(code)
                for k, v in dict({"Content-Type": "application/json", "Content-Length": str(len(data))},
                                 **(headers or {})).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                with service.lock:
                    service.requests.append((self.path, dict(self.headers), None))
                self._reply(200, {"data": [{"id": "models/small-1"}, {"id": "big-2"}, {"id": "text-embedding-3"},
                                           {"id": "no-chat", "capabilities": {"completion_chat": False}}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                with service.lock:
                    service.requests.append((self.path, dict(self.headers), body))
                content = json.loads(body["messages"][-1]["content"])
                result = service.answer(content["texts"], content)
                if isinstance(result, tuple):
                    return self._reply(*result)
                text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                self._reply(200, answer_of(text, anthropic=self.path.endswith("/messages")))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = "http://127.0.0.1:%d/v1" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def answer_of(text, anthropic=False, reason=None):
    if anthropic:
        return {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
                "stop_reason": reason or "end_turn", "usage": {"input_tokens": 120, "output_tokens": 30}}
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": reason or "stop"}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30}}


class Network:
    """Fake opener for the services of the list: answers in the same way, without any network."""

    def __init__(self, answer=None):
        self.answer = answer or (lambda texts, _request: {n: italian(t) for n, t in texts.items()})
        self.requests = []
        self.lock = threading.Lock()

    def __call__(self, req, timeout):
        request = json.loads(req.data.decode("utf-8")) if req.data else None
        with self.lock:
            self.requests.append((req, request))
        texts = json.loads(request["messages"][-1]["content"])["texts"] if request else {}
        result = self.answer(texts, request)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, dict) and ("choices" in result or "content" in result or "error" in result):
            return Response(json.dumps(result).encode("utf-8"))
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        return Response(json.dumps(answer_of(text, "anthropic" in req.full_url)).encode("utf-8"))

    def contents(self):
        return [json.loads(r["messages"][-1]["content"]) for _, r in self.requests if r]


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    data = project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "data")  # never the user's data
    os.makedirs(data, exist_ok=True)
    for name in ("SERVICE", "KEY", "MODEL", "ADDRESS"):
        os.environ.pop("PATCHSMITH_AI_" + name, None)
    clock = Clock()
    states = iter(range(10_000))
    lines_of_log = []

    def lim():
        return limiter.Limiter("ai", lines_of_log.append, os.path.join(base, "state-%d.json" % next(states)),
                               clock.current_time, clock.sleep)
    waits = []
    interruption_wait = interruption.wait_for

    def wait_for(seconds):
        waits.append(seconds)
        clock.t += seconds
    interruption.wait_for = wait_for

    def service(network, name="openai", model="small-1", allowed=True, **kw):
        ai = ai_service.AIService(name, key=KEY, model=model, log=lines_of_log.append, opener=network,
                                  limiter=kw.pop("limiter", None) or lim(), **kw)
        ai.allowed = allowed
        ai.rejects = {}
        return ai

    # --- 1. the two protocols, through a real connection to this PC
    for protocol in ("openai", "anthropic"):
        fake = Service()
        preset = dict(ai_service.SERVICES[protocol], address=fake.address)
        real, ai_service.SERVICES[protocol] = ai_service.SERVICES[protocol], preset
        try:
            ai = ai_service.AIService(protocol, key=" %s\n" % KEY, model="small-1", log=lines_of_log.append,
                                      limiter=lim())
            texts = ["Start game", "You have 3 coins", "Options"]
            done = ai.translate_lines(texts, "en", "it")
            path, headers, body = fake.requests[0]
            headers = {k.lower(): v for k, v in headers.items()}
            check("%s: translations in the order of the texts (%r)" % (protocol, done),
                  done == [italian(t) for t in texts] and len(fake.requests) == 1)
            if protocol == "openai":
                check("openai: POST /chat/completions, Bearer key, JSON answer and little reasoning asked",
                      path == "/v1/chat/completions" and headers["authorization"] == "Bearer " + KEY
                      and body["response_format"] == {"type": "json_object"} and body["reasoning_effort"] == "low"
                      and "x-api-key" not in headers)
                check("the languages in full in the instructions",
                      "from English into Italian" in body["messages"][0]["content"])
            else:
                check("anthropic: POST /messages, x-api-key, version, system apart, no temperature",
                      path == "/v1/messages" and headers["x-api-key"] == KEY and body["max_tokens"] >= 4096
                      and headers["anthropic-version"] == ai_service.ANTHROPIC_VERSION and body["system"]
                      and "authorization" not in headers and "temperature" not in body)
            check("%s: models from the service (%r)" % (protocol, ai.models()),
                  set(ai.models()) == {"small-1", "big-2"})
        finally:
            ai_service.SERVICES[protocol] = real
            fake.close()
    check("all the addresses of the list are https, or on this PC", all(
        v["address"].startswith("https://") or v["address"].startswith("http://localhost:")
        for k, v in ai_service.SERVICES.items() if k != "other"))

    # --- 2. answers written in their own way
    shapes = {
        "with a fence": lambda t, _r: "Here it is:\n```json\n%s\n```" % json.dumps(
            {n: italian(x) for n, x in t.items()}),
        "inside an object": lambda t, _r: {"translations": {n: italian(x) for n, x in t.items()}},
        "after a reasoning": lambda t, _r: "<think>{\"1\": \"no\"}</think>" + json.dumps(
            {n: italian(x) for n, x in t.items()}),
    }
    for name, shape in shapes.items():
        network = Network(shape)
        check("answer %s: read" % name, service(network).translate_lines(["Options", "Save"], "en", "it")
              == ["Opzioni", "Salva"] and len(network.requests) == 1)
    network = Network(lambda t, _r: '{"1": "Opzioni", "2": "Sal' if len(t) == 2 else {"1": "Salva"})
    check("answer cut halfway: the complete lines are kept, the other is asked again",
          service(network).translate_lines(["Options", "Save"], "en", "it") == ["Opzioni", "Salva"]
          and [list(c["texts"].values()) for c in network.contents()] == [["Options", "Save"], ["Save"]])

    # several requests at a time; Stop: the translations already paid for are kept
    network = Network()
    many = ["Door %d is open" % n for n in range(170)]
    done = service(network).translate_lines(many, "en", "it")
    check("170 lines: %d requests, each translation in its place" % len(network.requests),
          done == [italian(t) for t in many] and len(network.requests) == 5)

    def stopped_at_third(texts, _request):
        if len(network.requests) >= 3:
            raise interruption.Interrupted("stop")
        return {n: italian(t) for n, t in texts.items()}
    network = Network(stopped_at_third)
    ai = service(network)
    ai.parallel = 1
    e = error_of(ai.translate_lines, many, "en", "it")
    check("Stop: the lines already translated are kept", isinstance(e, interruption.Interrupted)
          and e.partials[:80] == [italian(t) for t in many[:80]] and not any(e.partials[80:]))

    # --- 3. options a model does not know: no longer sent
    def picky(_texts, request):
        if "reasoning_effort" in request:
            return http_error(400, json.dumps({"error": {
                "message": "Unsupported parameter: 'reasoning_effort' is not supported with this model.",
                "type": "invalid_request_error", "param": "reasoning_effort"}}).encode())
        return {n: italian(t) for n, t in _texts.items()}
    network = Network(picky)
    ai = service(network, model="old-model")
    check("option not supported: the request goes again without it, and from then on",
          ai.translate_lines(["Options"], "en", "it") == ["Opzioni"]
          and ai.translate_lines(["Save"], "en", "it") == ["Salva"]
          and ["reasoning_effort" in r for _, r in network.requests] == [True, False, False]
          and all("response_format" in r for _, r in network.requests))

    def old_claude(_texts, request):
        if request["max_tokens"] > 8192:
            return http_error(400, b'{"type": "error", "error": {"type": "invalid_request_error", "message": '
                                   b'"max_tokens: 16000 > 8192, which is the maximum allowed"}}')
        if "output_config" in request:
            return http_error(400, b'{"type": "error", "error": {"type": "invalid_request_error", "message": '
                                   b'"This model does not support the effort parameter."}}')
        return {n: italian(t) for n, t in _texts.items()}
    network = Network(old_claude)
    check("older Anthropic model: smaller answer and no effort",
          service(network, "anthropic", "old").translate_lines(["Options"], "en", "it") == ["Opzioni"]
          and len(network.requests) == 3)

    # --- 4. checks and second attempt
    def careless(texts, _request):
        first = len(network.requests) == 1
        wrong = {"You have [[0]] coins": "Hai delle monete", "Level 12 reached": "Livello 21 raggiunto",
                 "The old door is closed": "The old door is closed"}
        right = {"You have [[0]] coins": "Hai [[0]] monete", "Level 12 reached": "Livello 12 raggiunto",
                 "The old door is closed": "La vecchia porta è chiusa"}
        return {n: (wrong if first else right).get(t) or italian(t) for n, t in texts.items()}
    network = Network(careless)
    texts = ["You have [[0]] coins", "Options", "Level 12 reached", "The old door is closed"]
    done = service(network).translate_lines(texts, "en", "it")
    second = network.contents()[1]
    check("codes, numbers and language checked: only the wrong lines asked again (%r)" % (done,),
          done == ["Hai [[0]] monete", "Opzioni", "Livello 12 raggiunto", "La vecchia porta è chiusa"]
          and list(second["texts"].values()) == [texts[0], texts[2], texts[3]])
    check("the second time with the reason (%r)" % (second["notes"],),
          "[[0]]" in second["notes"]["1"] and "number" in second["notes"]["2"] and "Italian" in second["notes"]["3"])
    network = Network(lambda t, _r: {n: "Livello 21" if "12" in x else italian(x) for n, x in t.items()})
    ai = service(network)
    check("wrong twice: it stays in the original language, and it is said",
          ai.translate_lines(["Level 12", "Save"], "en", "it") == ["", "Salva"] and "Level 12" in ai.rejects
          and len(network.requests) == 2)
    check("a line rejected twice is not paid a third time",
          ai.translate_lines(["Level 12"], "en", "it") == [""] and len(network.requests) == 2)

    # contexts: key, official translations, room, letters missing in the font, glossary
    network = Network(lambda t, _r: {n: "Inizia" if x == "Start" else italian(x) for n, x in t.items()})
    ai = service(network)
    done = ai.translate_lines(["Start"], "en", "it", contexts=[{
        "key": "MENU_START", "references": {"fr": "Démarrer"}, "width": 8, "do_not_use": "è", "glossary": {},
        "listener": "woman"}])
    note = network.contents()[0]["notes"]["1"]
    check("contexts in the request (%s)" % note, done == ["Inizia"] and all(
        x in note for x in ("MENU_START", "French", "Démarrer", "8", "è", "a woman")))
    network = Network(lambda t, _r: {n: "Uccidi il blob" if len(network.requests) == 1 else "Uccidi la melma"
                                     for n in t})
    done = service(network).translate_lines(["Kill the Slime"], "en", "it", contexts=[{"glossary": {"Slime": "Melma"}}])
    check("glossary in the request; without the term one more attempt",
          done == ["Uccidi la melma"] and network.contents()[0]["glossary"] == {"Slime": "Melma"}
          and len(network.requests) == 2)
    network = Network(lambda t, _r: {n: "Uccidi il blob" for n in t})
    done = service(network).translate_lines(["Kill the Slime"], "en", "it", contexts=[{"glossary": {"Slime": "Melma"}}])
    check("term missing twice: the translation is kept, no endless attempts",
          done == ["Uccidi il blob"] and len(network.requests) == 2)

    # --- 5. content refused: only that line is lost
    def prudish(texts, _request):
        if any("forbidden" in t for t in texts.values()):
            return http_error(400, b'{"error": {"code": "content_filter", "message": "The prompt was filtered"}}')
        return {n: italian(t) for n, t in texts.items()}
    network = Network(prudish)
    texts = ["Text number %d" % n for n in range(8)]
    texts[5] = "a forbidden text"
    ai = service(network)
    done = ai.translate_lines(texts, "en", "it")
    check("refused by the service: only that line stays in the original language (%d requests)" % len(network.requests),
          [i for i, t in enumerate(done) if not t] == [5] and "refused by the service" in str(ai.rejects)
          and len(network.requests) <= 8)
    network = Network(lambda _t, _r: answer_of("", anthropic=True, reason="refusal"))
    check("refusal of the model (Anthropic): no error, the line stays",
          service(network, "anthropic").translate_lines(["Save"], "en", "it") == [""])

    # --- 6. errors in plain words
    errors = {
        "key": (401, {"error": {"message": "Incorrect API key provided: %s" % KEY, "code": "invalid_api_key"}}, "key"),
        "credit": (429, {"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}},
                   "credit"),
        "credit (402)": (402, {"error": {"message": "Insufficient Balance"}}, "credit"),
        "model": (404, {"error": {"message": "The model does not exist", "code": "model_not_found"}}, "small-1"),
        "permission": (403, {"error": {"message": "Country not supported"}}, "403"),
        "request": (400, {"error": {"message": "strange request with %s" % KEY}}, "strange request"),
    }
    messages = []
    for name, (code, body, expected) in errors.items():
        network = Network(lambda _t, _r: http_error(code, json.dumps(body).encode()))
        e = error_of(service(network).translate_lines, ["Save"], "en", "it")
        messages.append(str(e))
        check("error '%s' in plain words, no useless attempts: %s" % (name, e),
              type(e) is backend.BackendError and expected in str(e) and len(network.requests) <= 2)
    network = Network(lambda _t, _r: {"error": {"code": 402, "message": "Insufficient credits"}})
    check("error inside a good answer (OpenRouter)", "credit" in str(error_of(
        service(network, "openrouter").translate_lines, ["Save"], "en", "it")))
    messages.append(str(error_of(ai_service.AIService, "openai", key="", model="x", log=None, limiter=lim())))
    messages.append(str(error_of(ai_service.AIService, "openai", key=KEY, model="", log=None, limiter=lim())))
    check("key or model missing: said before starting (%s | %s)" % tuple(messages[-2:]),
          "Key" in messages[-2] and "List models" in messages[-1])

    # too many requests: the service's times
    del waits[:]
    network = Network(lambda t, _r: http_error(429, b'{"error": {"message": "slow down"}}', header={"Retry-After": "7"})
                      if len(network.requests) == 1 else {n: italian(x) for n, x in t.items()})
    check("too many requests: it waits the seconds the service says (%r)" % waits,
          service(network).translate_lines(["Save"], "en", "it") == ["Salva"] and 7 <= sum(waits) < 8)
    network = Network(lambda _t, _r: http_error(429, b"{}", header={"Retry-After": "7200"}))
    state = lim()
    ai = service(network, limiter=state)
    e = error_of(ai.translate_lines, ["Save"], "en", "it")
    check("two hours asked: paused until then, without trying again (%s)" % e,
          isinstance(e, backend.Blocked) and len(network.requests) == 1 and ai.pause()
          and state.current_block()["until"] >= clock.t + 7100)
    check("another service is not held by the pause",
          service(network, "mistral", limiter=state).pause() is None and state.current_block() is None)
    network = Network(lambda _t, _r: http_error(503, b"busy"))
    e = error_of(service(network).translate_lines, ["Save"], "en", "it")
    check("server down: a few attempts, then the reason (%s)" % e,
          "not responding" in str(e) and len(network.requests) == 4)

    # addresses: https, no redirect, no key inside
    refused = [a for a in ("http://example.com/v1", "ftp://example.com", "example.com/v1", "", "https://",
                           "https://user:pass@example.com/v1", "https://example.com/v1?key=1")
               if error_of(ai_service.check_address, a) is None]
    check("addresses not safe or not complete: refused (%r)" % refused, not refused)
    check("addresses accepted and cleaned", [ai_service.check_address(a) for a in (
        " https://example.com/v1/ ", "https://example.com/v1/chat/completions", "http://localhost:8080/v1")]
        == ["https://example.com/v1", "https://example.com/v1", "http://localhost:8080/v1"])
    target = Service()
    fake = Service(lambda _t, _c: (307, b"", {"Location": target.address + "/chat/completions"}))
    ai = ai_service.AIService("other", fake.address, KEY, "m", log=lines_of_log.append, limiter=lim())
    e = error_of(ai.translate_lines, ["Save"], "en", "it")
    check("redirect: not followed, the key does not go elsewhere (%s)" % e,
          "sends elsewhere" in str(e) and not target.requests)
    fake.close()
    target.close()

    # --- 7. the money
    asked = []
    network = Network()
    ai = service(network, allowed=False)
    check("nothing is sent without a yes", isinstance(error_of(ai.translate_lines, ["Save"], "en", "it"),
                                                      backend.BackendError) and not network.requests)
    ai_service.ASK = None
    check("no one to ask: it does not start", isinstance(error_of(ai.confirm, "Game", ["Save"]), backend.BackendError)
          and not ai.allowed)
    ai_service.ASK = lambda info: asked.append(info) or False
    e = error_of(ai.confirm, "Game", ["Save", "Options"])
    check("'No': like Stop, nothing sent", isinstance(e, ai_service.Declined)
          and isinstance(e, interruption.Interrupted) and not ai.allowed and not network.requests)
    question = ai_service.question(asked[0])
    check("the question says service, model, texts and characters",
          all(x in question for x in ("OpenAI", "small-1", "2 texts", "11 characters", "charges")))
    ai_service.ASK = lambda info: asked.append(info) or True
    ai.confirm("Game", ["Save", "Options"])
    again = service(network, allowed=False)
    again.confirm("Game", ["Save"])
    check("'Yes': once per game and session", len(asked) == 2 and ai.allowed and again.allowed)
    again.confirm("Game", ["x" * 5000])
    again.confirm("Another game", ["Save"])
    check("asked again for a much bigger amount and for another game", len(asked) == 4)
    # a model that gets every line wrong: it is all asked twice, and the second time was not in the amount agreed
    texts = ["The %s door of the tower does not open without a key" % w for w in
             ("old", "red", "tall", "small", "broken", "heavy", "wooden", "iron", "last", "first") for _ in range(30)]
    texts = ["%s, my friend number %d" % (t, i) for i, t in enumerate(texts)]
    for answer, name in ((False, "Game A"), (True, "Game B")):
        del asked[:]
        ai_service.ASK = lambda info: asked.append(info) or len(asked) == 1 or answer
        network = Network(lambda t, _r: dict(t))  # (gives back the original)
        ai = service(network, allowed=False)
        ai.confirm(name, texts)
        e = error_of(ai.translate_lines, texts, "en", "it")
        sent = sum(len(t) for c in network.contents() for t in c["texts"].values())
        agreed = sum(int(i["chars"] * 1.25) + 2000 for i in asked if answer or i is asked[0])
        check("lines asked twice beyond the amount agreed: asked again, then %s (%d questions, %d characters sent, %d "
              "agreed; %s)" % ("yes" if answer else "no", len(asked), sent, agreed, e), len(asked) == 2
              and sent <= agreed and (e is None if answer else isinstance(e, ai_service.Declined)
                                      and "are saved" in str(e) and len(e.partials) == len(texts)))
    del asked[:]
    ai_service.ASK = lambda info: asked.append(info) or True
    for host in ("a", "a", "b"):  # (the same name of the model, in two services of "Other")
        ai_service.AIService("other", "https://%s.example/v1" % host, KEY, "m", log=lines_of_log.append,
                             limiter=lim()).confirm("Game C", ["Save"])
    check("a yes for an address does not hold for another one (%d questions)" % len(asked), len(asked) == 2)
    asked[:] = [None] * 4
    ai_service.ASK = lambda info: asked.append(info) or True
    free = ai_service.AIService("lmstudio", model="m", log=lines_of_log.append, limiter=lim())
    free.confirm("Third game", ["Save"])
    check("a model on this PC: no key, no question", len(asked) == 4 and free.allowed)
    ai = service(network)
    ai.session_limit = len(ai_service.SYSTEM_WORDS) + 10  # (the instructions count too)
    ai.translate_lines(["Options"], "en", "it")
    e = error_of(ai.translate_lines, ["Continue"], "en", "it")
    check("limit of a game session (live translation): %s" % e, isinstance(e, backend.Blocked) and ai.pause())

    # --- 8. settings and choice
    settings = os.path.join(data, "settings.json")
    with open(settings, "w", encoding="utf-8") as f:
        json.dump({"backend": "ai", "ai_service": "mistral", "ai_keys": {"mistral": KEY}, "ai_models": {
            "mistral": "small-1"}}, f)
    ai = backend.create_backend("ai", lines_of_log.append)
    check("service, key and model from the settings", (ai.service, ai.key, ai.model) == ("mistral", KEY, "small-1"))
    os.environ.update(PATCHSMITH_AI_KEY="sk-of-the-variable", PATCHSMITH_AI_SERVICE="deepseek")
    check("the key of the variable goes only to its own service",
          ai_service.choice("deepseek")["key"] == "sk-of-the-variable" and not ai_service.choice("openai")["key"])
    os.environ.pop("PATCHSMITH_AI_KEY")
    os.environ.pop("PATCHSMITH_AI_SERVICE")
    check("the keys are taken out of a report", KEY not in report.clean("text %s" % KEY, report._secrets())
          and KEY not in json.dumps(report.clean_settings(json.load(open(settings, encoding="utf-8")))))
    typed = {"ai_service": "other", "ai_address": "https://example.com/v1?key=%s" % KEY}  # refused, but saved
    check("a key typed inside the address is taken out of a report too", KEY not in report.clean(
        json.dumps(typed), ai_service.secrets(typed)) and not ai_service.secrets({"ai_address": "https://a.com/v1"}))
    ok, message = backend.verify_translator("ai", {"service": "openai", "key": KEY, "model": "small-1",
                                                   "language": "it"}, opener=Network())
    check("Check: %s" % message, ok and "Inizia gioco" in message and KEY not in message)
    ok, message = backend.verify_translator("ai", {"service": "openai", "key": KEY, "model": "x"}, opener=Network(
        lambda _t, _r: http_error(401, b'{"error": {"code": "invalid_api_key", "message": "no"}}')))
    check("Check with a wrong key: %s" % message, not ok and "key" in message)

    # --- 9. a whole game
    game = os.path.join(base, "Fake Game")
    fake_web_game.create(game)
    network = Network()
    real_opener, ai_service._opener = ai_service._opener, network
    del asked[:]
    ai_service.ASK = lambda info: asked.append(info) or False
    log = []
    try:
        path, done, _outcome = automatic.analyze_and_translate(game, "en", "it", "ai", log.append)
        stopped = False
    except interruption.Interrupted:
        path, done, stopped = automatic.find_profile(game), False, True
    check("whole game, 'No': stopped before any request", stopped and not done and len(asked) == 1
          and not network.requests)
    ai_service.ASK = lambda info: asked.append(info) or True
    path, done, outcome = automatic.analyze_and_translate(game, "en", "it", "ai", log.append)
    sent = [t for c in network.contents() for t in c["texts"].values()]
    check("whole game: translated (%s, %d texts in %d requests)" % (outcome["outcome"].code, len(sent),
                                                                   len(network.requests)),
          path and len(sent) >= 6 and network.requests)
    p = Project(path, log.append)
    check("the translations are in the memory", any("vecchia porta" in v for v in p.memory.values()))
    good = {t for t in sent if t in p.memory}
    before = len(network.requests)
    automatic.analyze_and_translate(game, "en", "it", "ai", log.append)
    resent = [t for c in network.contents()[before:] for t in c["texts"].values() if t in good]
    check("second translation: nothing already translated is sent again (%r)" % resent[:3], not resent)
    # "Start over": the question comes before setting the translations aside
    ai_service._AGREED.clear()
    ai_service.ASK = lambda info: asked.append(info) or False
    e = error_of(automatic.start_over, game, log.append, backend="ai")
    check("'Start over' and then 'No': the translations stay where they are", isinstance(e, ai_service.Declined)
          and len(Project(path, log.append).memory) == len(p.memory) and asked[-1]["texts"] == len(p.memory))
    automatic.restore(game, log.append)

    # the check after playing: with a "No" the sentences stay for later, and the check goes on
    unity = os.path.join(base, "Fake Unity Game")
    os.makedirs(unity)
    profile_path = os.path.join(base, "unity.json")
    profile = {"name": "unity", "engine": "unity", "game_folder": unity, "source_language": "en",
               "target_language": "it", "backend": "ai"}
    with open(profile_path, "w", encoding="utf-8") as f:
        json.dump(profile, f)
    ai_service.ASK = lambda info: asked.append(info) or False
    before = len(network.requests)
    result = checks._redo_sentences(types.SimpleNamespace(
        path=profile_path, profile=profile, folder=unity, a="it", translator=None, log=log.append),
        {"The boat leaves at dawn": "?"}, {})
    check("'No' in the check after playing: %s" % result[1], result[0] is False and "not started" in result[1]
          and len(network.requests) == before)

    # from the command line
    other = os.path.join(base, "Another Game")
    file = os.path.join(other, *fake_web_game.create(other).split("/"))
    with open(file, encoding="utf-8") as f:
        text = f.read()
    with open(file, "w", encoding="utf-8", newline="\n") as f:  # (not the texts of the first game)
        f.write(text.replace("The ", "Now the ").replace("Your ", "Look, your "))
    before, out, real_input = len(network.requests), io.StringIO(), sys.stdin
    sys.stdin = io.StringIO()  # not a console
    command = ["auto", other, "--from", "en", "--to", "it", "--backend", "ai"]
    with contextlib.redirect_stdout(out):
        code = cli.main(command)
        spent = len(network.requests) - before
        accepted = cli.main(command + ["--accept-cost"])
    sys.stdin = real_input
    check("command line: without a console and without --accept-cost nothing is spent (%d, %d requests), with it yes "
          "(%d)" % (code, spent, accepted), code != 0 and not spent and "--accept-cost" in out.getvalue()
          and accepted == 0 and len(network.requests) > before)
    ai_service._opener = real_opener

    # --- 10. the live translator: only with the profile's consent
    profile = {"name": "live", "backend": "ai", "target_language": "it"}
    without = xunity_service.expected_translators(profile)
    here = ai_service.address()
    with_ = xunity_service.expected_translators(dict(profile, live_ai=here))
    chosen_only = xunity_service.expected_translators({"backend": "google", "live_ai": here, "target_language": "it"})
    check("live translation: the AI service only with a yes for this game (%r, %r)" % (without, with_),
          "ai" not in without and with_[0] == "ai" and "ai" not in chosen_only)
    # (the yes was for LM Studio, which is free: then another service was chosen for another game)
    before = xunity_service.expected_translators(dict(profile, live_ai=ai_service.SERVICES["lmstudio"]["address"]))
    check("live translation: a yes for a program on this PC does not hold for a service that charges (%r)" % before,
          "ai" not in before and here == ai_service.SERVICES["mistral"]["address"])
    live = xunity_service.create_translator("ai", lines_of_log.append)
    check("live translation: with a limit per session", live.allowed and live.session_limit)

    # --- 11. the key nowhere else
    leaks = [x for x in lines_of_log + log + messages + [out.getvalue()] if KEY.lower() in str(x).lower()]
    for root, _dirs, files in os.walk(base):
        for name in files:
            file = os.path.join(root, name)
            if os.path.abspath(file) != os.path.abspath(settings):
                with open(file, "rb") as f:
                    if KEY.lower().encode() in f.read().lower():
                        leaks.append(file)
    check("the key is only in the settings (%r)" % leaks[:3], not leaks)
    interruption.wait_for = interruption_wait

    passed = sum(e for _, e in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
