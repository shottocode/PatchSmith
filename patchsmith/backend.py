"""Interchangeable translation backends. Each backend translates a list of short lines."""
import collections
import concurrent.futures
import datetime
import html
import http.client
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib

from . import familiar, glossary, interruption, legacy, main_character, progress, vulgar
from .system import https_context
from .text import DETAIL

MAX_BLOCK = 4000  # characters per request (margin below the roughly 5,000 accepted)


class BackendError(Exception):
    """The translation service cannot be reached or rejects the requests.

    code: the outcome for the interface (see outcome.py), e.g. TRANSLATOR_MISSING; command: what to type on the
    command line to fix it (only the command line shows it: the messages talk about the interface's buttons)."""

    def __init__(self, message="", code=None, command=None):
        super().__init__(message)
        self.code = code
        self.command = command


class Backend:
    name = "base"

    def translate_lines(self, lines, origin, dest_lang):
        """Translates each line (without line breaks). Returns a list of the same length."""
        raise NotImplementedError


class Fake(Backend):
    """Test backend: does not use the network, puts [it] before the text. Its translations end up in a separate
    translation memory (*.prova.json), so they do not pollute the real one."""

    name = "fake"

    def translate_lines(self, lines, origin, dest_lang):
        interruption.check()
        return ["[%s] %s" % (dest_lang, r) for r in lines]


class NoTranslator(Backend):
    """"none": only the translations already saved and those of a shared translation (see its receive)."""

    name = "none"

    def pause(self):
        from .shared_translation import WITHOUT_TRANSLATOR
        return WITHOUT_TRANSLATOR

    def translate_lines(self, lines, origin, dest_lang):
        raise BackendError(self.pause(), "TRANSLATOR_MISSING")


class NotInstalled(Backend):
    """The local translator, still to be installed. The game is read all the same and the translations already saved
    are used; the work stops at the first text to translate (Project._translate_missing asks confirm), before the game
    is changed. So whoever has to download a few GB knows first that the game can be translated and how long it takes:
    error.texts are the lengths of the texts to translate."""

    name = "local"
    limited = False

    def __init__(self, error, log=print):
        self.error, self.log = error, log

    def confirm(self, _game, missing):
        from . import ollama
        self.error.texts = [len(t) for t in missing]
        if missing:
            self.log("  To translate %d texts: %s with the Quality model, %s with the Fast one. (Times measured with a "
                     "graphics card with 8 GB of memory.)" % (
                         len(missing), *(progress.duration(ollama.expected_seconds(k, self.error.texts))
                                         for k in ("7b", "1.8b"))))
        raise self.error

    def translate_lines(self, lines, origin, dest_lang):
        raise self.error


# invisible characters that Google sometimes inserts (e.g."​​gli"): in games they can show up
# as little squares or, in XNA, make the game crash
_INVISIBLE = dict.fromkeys(map(ord, "​⁠﻿"))


def clean(text):
    return text.translate(_INVISIBLE)


def _split_long(line, maximum=MAX_BLOCK):
    """Splits a line that is too long into pieces by sentences (or by spaces) of at most `maximum` characters."""
    pieces, current = [], ""
    for sentence in re.split(r"(?<=[.!?。！？])\s+", line):
        if len(sentence) > maximum and current:  # the previous sentence first: the order must not change
            pieces.append(current)
            current = ""
        while len(sentence) > maximum:  # huge sentence without punctuation: cut on the spaces
            cut = sentence.rfind(" ", 0, maximum)
            cut = cut if cut > 0 else maximum
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + 1 + len(sentence) > maximum:
            pieces.append(current)
            current = sentence
        else:
            current = (current + " " + sentence) if current else sentence
    if current:
        pieces.append(current)
    return pieces


class Blocked(BackendError):
    """The service rejected the requests (or is paused because of a previous rejection): we do not insist."""


def _default_opener(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout, context=https_context())


def _read_error(e):
    """(Short) body of an HTTP error response, always closing it."""
    try:
        return e.read(2000) or b""
    except (OSError, ValueError, http.client.HTTPException):
        return b""
    finally:
        try:
            e.close()
        except (OSError, ValueError):
            pass


UA = "Patchsmith/%s (Video Game Translator)"


def _ua():
    from . import __version__
    return UA % __version__


class GoogleFree(Backend):
    """Free web endpoint of Google Translate (unofficial, without a key).

    Google does not publish limits and can reject automated access entirely: PatchSmith goes slowly (rate limiter
    with cautious margins, shared between the interface and the command line) and at the FIRST rejection it stops
    and remembers until when not to retry, without insisting and without looking for other ways around the block.
    """

    name = "google"
    URL = "https://translate.googleapis.com/translate_a/single"
    max_chars = 3600  # a group of texts = one request (the placeholders make the text a bit longer)
    max_texts = 150
    NETWORK_WAITS = (10, 30)

    def __init__(self, log=print, opener=None, limiter=None):
        from .limiter import Limiter
        self.log = log
        self.opener = opener or _default_opener
        self.limiter = limiter or Limiter("google", log)

    def pause(self):
        return self.limiter.pause()

    def estimate(self, chars_per_request):
        return self.limiter.estimate(chars_per_request)

    def _block(self, http_code, detail):
        raise Blocked(self.limiter.blocked(http_code, detail))

    def _request(self, text, origin, dest_lang):
        from .limiter import Paused
        # (its 'pt' is the Portuguese of Brazil, and it has only one Spanish)
        target = {"pt-BR": "pt", "es-419": "es"}.get(dest_lang, dest_lang)
        params = urllib.parse.urlencode({"client": "gtx", "sl": origin, "tl": target, "dt": "t"})
        body = urllib.parse.urlencode({"q": text}).encode("utf-8")
        errors = 0
        while True:
            interruption.check()
            try:
                self.limiter.before_request(len(text))
            except Paused as e:
                raise Blocked(str(e)) from e
            req = urllib.request.Request(self.URL + "?" + params, data=body, headers={
                "Content-Type": "application/x-www-form-urlencoded;charset=utf-8", "User-Agent": _ua()})
            try:
                with self.opener(req, 30) as response:
                    final = response.geturl() or ""
                    kind = response.headers.get("Content-Type", "") if response.headers else ""
                    raw = response.read()
                if "consent.google" in final:
                    raise BackendError("Google is asking you to accept cookies (consent page): Unfortunately, this "
                                       "translator cannot be used from this computer. Please choose a different "
                                       "translator.")
                if "/sorry" in final or "html" in kind.lower():
                    self._block(200, "block page instead of the translation")
                data = json.loads(raw.decode("utf-8"))
                if not (isinstance(data, list) and data and isinstance(data[0], (list, type(None)))):
                    raise BackendError("Google replied in an unexpected format: try again later.")
                translated_text = "".join(seg[0] for seg in (data[0] or []) if isinstance(seg, list) and seg
                                         and isinstance(seg[0], str))
                self.limiter.ok()
                return clean(translated_text)
            except urllib.error.HTTPError as e:
                error_body = _read_error(e).lower()
                final = e.geturl() or ""
                error_content_type = (e.headers.get("Content-Type", "") if e.headers else "").lower()
                html_error = b"<html" in error_body or b"<!doctype html" in error_body or "html" in error_content_type
                if e.code in (429, 403) or "/sorry" in final or html_error or b"unusual traffic" in error_body:
                    self._block(e.code, 'Google "Sorry" page' if b"sorry" in error_body else None)
                if 400 <= e.code < 500:
                    raise BackendError("Google rejects the request (HTTP %d): check the chosen languages (%s -> %s)"
                                        % (e.code, origin, dest_lang)) from e
                error = "HTTP %d" % e.code
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, IndexError, TypeError) as e:
                error = e
            errors += 1
            if errors > len(self.NETWORK_WAITS):
                raise BackendError("Google is unavailable (%s): Please try again later." % error)
            wait = self.NETWORK_WAITS[errors - 1]
            self.log("    ! network error (%s): retrying in %d s (attempt %d of %d)"
                     % (error, wait, errors + 1, len(self.NETWORK_WAITS) + 1))
            interruption.wait_for(wait)

    def _translate_indices(self, parts, indices, translated_items, origin, dest_lang, depth=0):
        """Translates a block of lines; if Google merges or splits lines, retries in halves (at most 3 times), so a
        burst of requests never starts. The lines that do not line up stay untranslated."""
        text = "\n".join(parts[k][1] for k in indices)
        response = self._request(text, origin, dest_lang).split("\n")
        if len(response) == len(indices):
            for k, t in zip(indices, response):
                translated_items[k] = t.strip()
            return
        if depth >= 3 or len(indices) == 1:
            self.log("    ! %d misaligned lines in the response: left untranslated" % len(indices))
            return
        half = len(indices) // 2
        self.log("    misaligned lines: retrying in two halves (%d + %d lines)" % (half, len(indices) - half))
        self._translate_indices(parts, indices[:half], translated_items, origin, dest_lang, depth + 1)
        self._translate_indices(parts, indices[half:], translated_items, origin, dest_lang, depth + 1)

    def translate_lines(self, lines, origin, dest_lang):
        # Lines that are too long are split by sentences and then put back together.
        parts = []  # (line index, piece)
        for i, r in enumerate(lines):
            for piece in (_split_long(r) if len(r) > MAX_BLOCK else [r]):
                parts.append((i, piece))
        blocks = _blocks([p for _, p in parts], MAX_BLOCK)
        translated_items = [None] * len(parts)

        def results():
            joined = [[] for _ in lines]
            for (i, _), t in zip(parts, translated_items):
                joined[i].append(t)
            return ["" if any(t is None for t in r) else " ".join(r) for r in joined]
        try:
            for n, indices in enumerate(blocks, 1):
                self.log("    block %d/%d (%d rows)" % (n, len(blocks), len(indices)))
                self._translate_indices(parts, indices, translated_items, origin, dest_lang)
        except BaseException as e:  # block or "Stop" halfway: the lines already translated stay usable
            e.partials = results()
            raise
        return results()


def _blocks(pieces, maximum, texts_limit=None):
    """Indices of the pieces grouped into blocks of at most 'maximum' characters (line breaks included)."""
    blocks, block, length = [], [], 0
    for k, piece in enumerate(pieces):
        if block and (length + len(piece) + 1 > maximum or (texts_limit and len(block) >= texts_limit)):
            blocks.append(block)
            block, length = [], 0
        block.append(k)
        length += len(piece) + 1
    if block:
        blocks.append(block)
    return blocks


# --- DeepL (official API, personal key: free up to 500,000 characters a month) ----------------------

def _deepl_language(code, dest_lang):
    from .language import comparison_key, variety
    c = (code or "").replace("_", "-")
    base = c.split("-")[0].lower()
    if base == "zh":
        return ("ZH-HANT" if comparison_key(c) == "zh-hant" else "ZH-HANS") if dest_lang else "ZH"
    if dest_lang and base == "en":
        return "EN-GB" if c.lower() in ("en-gb", "en-uk") else "EN-US"
    if dest_lang and base == "pt":
        return "PT-BR" if c.lower() == "pt-br" else "PT-PT"
    if dest_lang and variety(c) == "es-419":
        return "ES-419"
    return {"no": "NB"}.get(base, base.upper())


class _Rejected(BackendError):
    """DeepL rejects the content of the request (HTTP 400): the same request would be rejected again."""


class DeepL(Backend):
    """Official DeepL API with the user's key (free account: 500,000 characters a month). Free keys end with ':fx'
    and use api-free.deepl.com. Lists of texts are sent: no lines to line up.

    With each request go the informal tone, as in the local translator (prefer_less: where DeepL has no informal tone
    it uses the usual one, without errors), and one sentence of context (not translated, and not counted among the
    characters of the account)."""

    name = "deepl"
    max_texts = 50
    max_chars = 30_000
    WAITS = (5, 15, 45)
    LONGEST_WAIT = 300.0  # seconds: at most those asked by DeepL (Retry-After) before retrying
    STYLE = {"formality": "prefer_less",
             "context": "This is a text of a video game: a menu entry, an item, a skill, a message or a line of "
                        "dialogue addressed to the player."}
    refused = set()  # what DeepL rejected in this session ("style", "ES-419"): no longer sent

    def __init__(self, key, log=print, opener=None, limiter=None):
        from .limiter import Limiter
        key = "".join((key or "").split()).replace("\u200b", "").replace("\ufeff", "")
        if not key:
            raise BackendError("To use DeepL you need your key (free): create a DeepL API Free account at "
                               "deepl.com/pro-api and paste it into the 'DeepL key' field (or into the "
                               "PATCHSMITH_DEEPL variable).", "TRANSLATOR_MISSING")
        if not re.fullmatch(r"[0-9A-Za-z:-]+", key):
            raise BackendError("The DeepL key contains invalid characters: copy it from the DeepL website.",
                                "TRANSLATOR_MISSING")
        self.key = key
        self.from_variable = False
        self.base = "https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com"
        self.log = log
        self.opener = opener or _default_opener
        self.limiter = limiter or Limiter("deepl", log)

    def pause(self):
        return self.limiter.pause()

    def estimate(self, chars_per_request):
        return self.limiter.estimate(chars_per_request, response_duration=1.0)

    def verify(self):
        """(characters used, limit) of this month: proves that the key works (GET /v2/usage, no text)."""
        data = self._call("/v2/usage")
        return int(data.get("character_count") or 0), int(data.get("character_limit") or 0)

    def _call(self, path, body=None):
        from .limiter import Paused
        errors = 0
        while True:
            interruption.check()
            try:
                self.limiter.before_request(len(body or b""))
            except Paused as e:
                raise Blocked(str(e)) from e
            req = urllib.request.Request(self.base + path, data=body, headers={
                "Authorization": "DeepL-Auth-Key " + self.key, "Content-Type": "application/json",
                "User-Agent": _ua()})
            try:
                try:
                    response = self.opener(req, 60)
                except (ValueError, UnicodeError) as e:  # request that cannot be built (e.g. the key): never retry
                    raise BackendError("I can't prepare the request for DeepL (%s): check the key."
                                        % type(e).__name__) from None
                with response:
                    data = json.loads(response.read().decode("utf-8"))
                self.limiter.ok()
                return data
            except urllib.error.HTTPError as e:
                detail = _read_error(e).decode("utf-8", "replace")[:200]
                if e.code == 403:
                    raise BackendError("DeepL doesn't accept the key (HTTP 403): make sure you copied all of it into "
                                       "the 'DeepL key' field%s." % (" (now taken from the PATCHSMITH_DEEPL "
                                                                         "variable)"
                                                                         if self.from_variable else "")) from e
                if e.code == 456:
                    raise BackendError("You've used up this month's free DeepL characters: the translations done stay "
                                       "saved; resume next month or choose another translator.") from e
                if e.code == 400:
                    raise _Rejected("DeepL rejects the request (%s): maybe the language isn't supported."
                                    % detail) from e
                if e.code != 429 and e.code < 500:
                    raise BackendError("DeepL: HTTP error %d (%s)" % (e.code, detail)) from e
                error = "HTTP %d" % e.code
                suggested_wait = e.headers.get("Retry-After") if e.headers else None
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                error, suggested_wait = type(e).__name__, None  # never the error's text: it can contain the key
            errors += 1
            if errors > len(self.WAITS):
                raise BackendError("DeepL is currently unavailable (%s): please try again later." % error)
            try:
                wait = min(self.LONGEST_WAIT, float(suggested_wait)) if suggested_wait else \
                    self.WAITS[errors - 1]
            except ValueError:
                wait = self.WAITS[errors - 1]
            self.log("    ! DeepL: %s, I'll try again in %d seconds (attempt %d of %d)"
                     % (error, wait, errors + 1, len(self.WAITS) + 1))
            interruption.wait_for(wait)

    def usage(self):
        """(characters used, limit) of the month, or None."""
        try:
            data = self._call("/v2/usage")
            return data.get("character_count"), data.get("character_limit")
        except BackendError:
            return None

    def _ask(self, request):
        """The answer to a translation request. If DeepL rejects it (HTTP 400) it is sent once more without the tone and
        the context; for Latin American Spanish, then with DeepL's other Spanish. What turns out to be the reason is no
        longer sent in this session. If it is rejected anyway, the reason is another one: the error stays."""
        target, error = request["target_lang"], None
        choices = [(t, style) for t in ([target, "ES"] if target == "ES-419" else [target]) for style in (True, False)
                   if t not in self.refused and not (style and "style" in self.refused)]
        for t, style in choices:
            body = dict(request, target_lang=t, **(self.STYLE if style else {}))
            try:
                data = self._call("/v2/translate", json.dumps(body, ensure_ascii=False).encode("utf-8"))
            except _Rejected as e:
                error = error or e
                continue
            if t != target and target not in self.refused:
                self.refused.add(target)
                self.log("    ! DeepL doesn't accept Latin American Spanish: I'm asking for its other Spanish")
            if not style and "style" not in self.refused:
                self.refused.add("style")
                self.log(DETAIL + "    (DeepL refused the informal tone and the context: no longer sent)")
            return data
        raise error

    def translate_lines(self, lines, origin, dest_lang):
        output = []
        for indices in _blocks(lines, self.max_chars, self.max_texts):
            request = {"text": [lines[k] for k in indices], "target_lang": _deepl_language(dest_lang, True)}
            if origin and origin != "auto":
                request["source_lang"] = _deepl_language(origin, False)
            self.log("    DeepL: %d texts" % len(indices))
            data = self._ask(request)
            translations = [t.get("text", "") for t in data.get("translations", [])]
            if len(translations) != len(indices):
                raise BackendError("DeepL provided %d translations instead of %d"
                                   % (len(translations), len(indices)))
            output += [clean(t) for t in translations]
        return output


# --- MyMemory (public API, no account: 5,000 characters a day, 50,000 with your own email) ------------------

def _split_bytes(line, maximum=480):
    """Pieces of at most 'maximum' UTF-8 bytes (MyMemory accepts at most 500 bytes per request)."""
    pieces = []
    for piece in _split_long(line, maximum):
        while len(piece.encode("utf-8")) > maximum:
            # how many characters really fit in 'maximum' bytes (even with mixed text, e.g. Japanese + English)
            cut = max(1, len(piece.encode("utf-8")[:maximum].decode("utf-8", "ignore")))
            space = piece.rfind(" ", 0, cut)
            cut = space if space > 0 else cut
            pieces.append(piece[:cut])
            piece = piece[cut:].lstrip()
        if piece:
            pieces.append(piece)
    return pieces


class MyMemory(Backend):
    """Public API of MyMemory (Translated): no account. Without email 5,000 characters a day, with your own email
    (parameter 'de') 50,000. One request per line (at most 500 bytes)."""

    name = "mymemory"
    URL = "https://api.mymemory.translated.net/get"
    max_texts = 10  # one request per line: small groups, so a block halfway loses little
    max_chars = 800
    QUOTA = (5_000, 50_000)  # characters a day without / with email

    def requests(self, texts):
        """Characters of each request that will be sent (one per line, several pieces for long lines)."""
        return [len(p) for t in texts for p in (_split_bytes(t) if len(t.encode("utf-8")) > 480 else [t])]

    def quota(self):
        return self.QUOTA[1] if self.email else self.QUOTA[0]

    def verify(self):
        """Translates "Hello" (5 characters) with the given email: MyMemory answers and accepts the email. There is no
        account to check: the email only serves to get more characters a day."""
        return self._request("Hello", "en", "it")

    def __init__(self, email=None, log=print, opener=None, limiter=None):
        from .limiter import Limiter
        self.email = (email or "").strip() or None
        self.log = log
        self.opener = opener or _default_opener
        self.limiter = limiter or Limiter("mymemory", log)

    def pause(self):
        block = self.limiter.current_block()
        if block and block.get("kind") == "quota" and self.email and not block.get("with_email"):
            self.limiter.reset()  # quota without email used up: with the email we can go on
            return None
        return self.limiter.pause()

    def estimate(self, chars_per_request):
        return self.limiter.estimate(chars_per_request, response_duration=0.8)

    def _quota_used_up(self):
        now = datetime.datetime.fromtimestamp(self.limiter.current_time())
        tomorrow = (now + datetime.timedelta(days=1)).replace(hour=0, minute=30, second=0, microsecond=0)
        self.limiter.blocked(429, "free daily characters have been used up", until=tomorrow.timestamp(),
                                 extra={"with_email": bool(self.email)})
        return ("You've used today's free MyMemory characters (%s): the translations done stay saved, resume "
                "tomorrow%s." % ("50,000 with your email address" if self.email else "5,000 without email",
                                        "" if self.email else " or enter your email address to reach 50,000"))

    def _request(self, text, origin, dest_lang):
        from .limiter import Paused
        params = {"q": text, "langpair": "%s|%s" % (origin, dest_lang)}
        if self.email:
            params["de"] = self.email
        errors = 0
        while True:
            interruption.check()
            try:
                self.limiter.before_request(len(text))
            except Paused as e:
                raise Blocked(str(e)) from e
            req = urllib.request.Request(self.URL + "?" + urllib.parse.urlencode(params),
                                         headers={"User-Agent": _ua()})
            try:
                with self.opener(req, 30) as response:
                    data = json.loads(response.read().decode("utf-8"))
                state = str(data.get("responseStatus"))
                translated = (data.get("responseData") or {}).get("translatedText") or ""
                if data.get("quotaFinished") or state == "429" or "MYMEMORY WARNING" in translated.upper():
                    raise Blocked(self._quota_used_up())
                if state != "200":
                    if "LENGTH" in str(data.get("responseDetails", "")).upper():
                        self.log("    ! MyMemory: text too long, left untranslated")
                        return ""  # it only concerns this line: the work goes on
                    raise BackendError("MyMemory rejects the request (%s): %s" % (state, data.get("responseDetails")))
                self.limiter.ok()
                return clean(html.unescape(translated))
            except urllib.error.HTTPError as e:
                _read_error(e)
                if e.code == 429:
                    raise Blocked(self._quota_used_up()) from e
                if e.code < 500:
                    raise BackendError("MyMemory: HTTP error %d" % e.code) from e
                error = "HTTP %d" % e.code
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                error = e
            errors += 1
            if errors > 2:
                raise BackendError("MyMemory is not responding (%s): try again later." % error)
            self.log("    ! MyMemory: %s, retrying in %d s" % (error, 10 * errors))
            interruption.wait_for(10 * errors)

    def translate_lines(self, lines, origin, dest_lang):
        output = []
        try:
            for line in lines:
                pieces = _split_bytes(line) if len(line.encode("utf-8")) > 480 else [line]
                translated_items = [self._request(p, origin, dest_lang).strip() for p in pieces]
                output.append("" if any(not t for t in translated_items) else " ".join(translated_items))
        except BaseException as e:  # quota used up or "Stop" halfway: the lines already translated are not lost
            e.partials = output + [""] * (len(lines) - len(output))
            raise
        return output


# --- Local translator (Ollama + Hy-MT3 on the user's PC: no limits, no blocks) -----------------------------

ENGLISH_NAMES = {
    "en": "English", "it": "Italian", "fr": "French", "de": "German", "es": "Spanish", "pt": "Portuguese",
    "pt-BR": "Brazilian Portuguese", "ru": "Russian", "pl": "Polish", "ja": "Japanese", "ko": "Korean",
    "zh-CN": "Chinese (Simplified)", "zh-TW": "Chinese (Traditional)", "zh": "Chinese", "nl": "Dutch",
    "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish", "cs": "Czech", "hu": "Hungarian",
    "ro": "Romanian", "el": "Greek", "tr": "Turkish", "uk": "Ukrainian", "ar": "Arabic", "he": "Hebrew",
    "th": "Thai", "vi": "Vietnamese", "id": "Indonesian", "hi": "Hindi", "es-419": "Latin American Spanish",
}
# The prompts of Hy-MT3, as its authors recommend them (huggingface.co/tencent/Hy-MT3-7B-GGUF): the plain one, with the
# terms of the user's glossary before it, or with something to respect. In the tests of December 2026 (305 sentences of
# three games, against their official translations) everything else made the translations worse: a description of the
# game, the key of the text, its official translations into other languages. Nor does it need to be told to keep the
# numbers and the codes: it does, and the small model sometimes copied those instructions into its answer.
PROMPT_HY = ("Translate the following text into {tl}. Note that you should only output the translated result without "
             "any additional explanation:\n\n{text}")
PROMPT_HY_TERMS = "Reference the following translations:\n%s\n\n"
PROMPT_HY_TERM = "%s translates to %s"
PROMPT_HY_TASKS = ("[Source Text]\n{text}\n\n[Translation Tasks]\n{tasks}\n{last}. Translate the [Source Text] into "
                   "{tl}. Only output the translated result without any additional explanation.")
PROMPT_HY_LENGTH = ("The translation must be at most %d characters long: use a shorter word or synonym if needed, "
                    "keeping the meaning.")
PROMPT_HY_ROOM = "The translation must be at most %d characters long: say the same thing in fewer words."
# for the sentences said to the main character, or by someone (see main_character)
PROMPT_HY_STYLE = ("Please translate the following text into {tl}. Note that the translation style must strictly "
                   "conform to [{style}]:\n\n{text}")
# how each model marks the user's turn and its own (the request goes to the model as it is, without Ollama's template)
TURN_HY = {"1.8b": "<\uff5chy_begin\u2581of\u2581sentence\uff5c><\uff5chy_User\uff5c>%s<\uff5chy_Assistant\uff5c>",
           "7b": "<|startoftext|>%s<|extra_0|>"}
# TranslateGemma, the models of the versions before 0.8.0. Its list of languages has pt-BR but not es-419: the Spanish
# of Mexico is the closest one with a code
TRANSLATEGEMMA_CODES = {"es-419": "es-MX"}
# official format of the TranslateGemma prompt (ollama.com/library/translategemma): two lines, two empty lines, text
# The official TranslateGemma prompt with one line of context: in the tests on Forager (October 2026) it improved
# the short names ("max hp" -> "punti vita massimi", "buffs" -> "effetti positivi") and the informal "tu" to the
# player.
PROMPT_TRANSLATEGEMMA = (
    "You are a professional {sl} ({sc}) to {tl} ({tc}) translator. Your goal is to accurately convey the meaning "
    "and nuances of the original {sl} text while adhering to {tl} grammar, vocabulary, and cultural "
    "sensitivities.\nThe text is a string from a video game (item names, skills, menus or dialogue); address the "
    "player informally.\n{context}Produce only the {tl} translation, without any additional explanations or "
    "commentary. Please translate the following {sl} text into {tl}:\n\n\n{text}")
# Context per line (tests on Forager, October 2026: 4B from 43% to 64% good translations, 12B from 73% to 80%):
# the text's key in the file (without the final number) and the game's official translations, not to be copied.
KEY_CONTEXT = "In the game's files this text has the identifier \"%s\", a hint of where it appears.\n"
REFERENCES_CONTEXT = ("The game's official translations of this text into other languages, only to understand its "
                        "meaning (write your answer in %s, do not copy them; names of people and games stay as in "
                        "the original): %s\n")
# second attempt after a rejection because of the numbers (tests: '200% more' -> 'il doppio' fixed into
# 'il 200% in piu'')
PLACEHOLDER_FIX = ("Copy every marker like [[0]], [[1]] exactly as written, around the same words: they are "
                         "game codes.\n")
NUMBERS_FIX = ("Keep every number exactly as written in the original: digits stay digits (200% stays 200%, "
                     "1 stays 1) and numbers written in words stay words.\n")
# text re-translated because the previous translation could not be written to the game (see Project.apply)
CHARS_FIX = "The game's font cannot draw these characters, so do not use them: %s\n"
# short label requested again because the translation was too long for its space (Project._shorten)
WIDTH_CONTEXT = ("In the game this text is a short label with little space: the %s translation must be at most %d "
                      "characters long. Use a shorter word or synonym if needed, keeping the meaning.\n")
# the same for a whole sentence, too long for the window that shows it (RPG Maker's descriptions)
ROOM_CONTEXT = ("In the game this text has little space: the %s translation must be at most %d characters long. "
                "Say the same thing in fewer words.\n")
# the terms of the glossary the user wrote for this game (see glossary.py)
GLOSSARY_CONTEXT = "Translate these terms as given, adapting them to the sentence (plural, articles): %s\n"
# the main character is a woman or a man (see main_character)
PROMPT_LISTENER = "This text is said to the main character of the game, who is a %s.\n"
PROMPT_SPEAKER = "This text is said by a %s.\n"
_CONTROL_CHARS = re.compile(r"<\s*/?\s*(?:end_of_turn|start_of_turn)\s*>|<\|[^|>]*\|>|<｜[^｜>]*｜?>")
_PREAMBLE = re.compile(r"^\s*(?:translation|translated text|traduzione|testo tradotto|here is the translation|"
                        r"here's the translation|ecco la traduzione|note|nota)\b[^:\n]{0,40}:", re.I)
_REFUSAL = re.compile(r"^\s*(?:i can'?t|i cannot|i'm sorry|i am sorry|i'm unable|i am unable|as an ai|mi dispiace|"
                      r"non posso|non sono in grado)\b.{0,80}?\b(?:translat\w*|tradu\w*|assist\w*|"
                      r"this (?:text|request|content)|questo (?:testo|contenuto))", re.I | re.S)
# a title of the request copied into the answer: "[Source Text]", "[Compiti di traduzione]" (not the codes "[[0]]")
_HEADING = re.compile(r"(?<!\[)\[[^\W\d][^\[\]\n]{7,40}\](?!\])")
_BRACKET = re.compile(r"(?<!\[)\[(?!\[)|[\u3008\u300a\u300c\u300e\u3010\u3014\u3016\uff3b]")  # those of the game's text
_OTHER_SCRIPT = re.compile(r"[Ѐ-ӿ぀-ヿ㐀-䶿一-鿿가-힯]")
_ENGLISH_WORDS = re.compile(r"\b(the|of|and|you|your|to|is|are|with|for|this|that)\b", re.I)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_ENDS_SENTENCE = re.compile(r"[.!?:;\u2026\u3002\uff01\uff1f][\"')\]\u201d\u00bb\u300d\u300f\uff09]*$")
# numbers in words accepted in place of digits ("1 or more" -> "uno o piu'"): only unambiguous words (no articles
# like 'un'/'a', no 'sei' which is also 'tu sei'). English and the ideograms have their own reader (_english_values,
# _ideogram_values); for a language that is not here see _numbers_in_words
_KOREAN_COUNTER = r"(?=\s?(?:개|명|번|마리|배|시간|가지|장|자루|달|사람|권|쌍))"
_NUMBERS_IN_WORDS = {
    "en": {}, "zh": {},
    "it": {1: "uno|una", 2: "due", 3: "tre", 4: "quattro", 5: "cinque", 7: "sette", 8: "otto", 9: "nove", 10: "dieci"},
    "fr": {1: "une?(?= ou plus)", 2: "deux", 3: "trois", 4: "quatre", 5: "cinq", 6: "six", 7: "sept",
           8: "huit", 9: "neuf", 10: "dix"},
    "es": {1: "un[oa]?(?= o más)", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete",
           8: "ocho", 9: "nueve", 10: "diez"},
    "de": {1: "eine?[nr]?(?= oder mehr)", 2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs",
           7: "sieben", 8: "acht", 9: "neun", 10: "zehn"},
    "pt": {1: "uma?(?= ou mais)", 2: "dois|duas", 3: "três", 4: "quatro", 5: "cinco", 6: "seis", 7: "sete",
           8: "oito", 9: "nove", 10: "dez"},
    "ru": {1: "один|одн(?:а|о|у|ого|ой|ому|им|ом)", 2: "дв(?:а|е|ух|ум|умя|ое|оих|оим)",
           3: "три|тр(?:[её]х|[её]м|емя|ое|оих|оим)", 4: "четыр(?:е|[её]х|[её]м|ьмя)|четверо|четверых",
           5: "пят(?:ь|и|ью|еро|ерых)", 6: "шест(?:ь|и|ью|еро)", 7: "сем(?:ь|и|еро)", 8: "вос(?:емь|ьми|емью|ьмью)",
           9: "девят(?:ь|и|ью)", 10: "десят(?:ь|и|ью)"},
    "uk": {1: "один|одн(?:а|е|у|ого|ієї|ому|им|ією)", 2: "дв(?:а|і|ох|ом|ома|оє)", 3: "три|тр(?:ьох|ьом|ьома|оє)",
           4: "чотири|чотир(?:ьох|ьом|ма)|четверо", 5: "п['’ʼ]ят(?:ь|и|ьох|еро)", 6: "шість|шести|шістьох",
           7: "сім|семи|сімох", 8: "вісім|восьми|вісьмох", 9: "дев['’ʼ]ят(?:ь|и|ьох)", 10: "десят(?:ь|и|ьох)"},
    "pl": {1: "jeden|jedn(?:a|o|ą|ego|ej|emu|ym)", 2: "dwa|dwie|dwaj|dwóch|dwom|dwoma|dwiema|dwoje",
           3: "trzy|trzej|trzech|trzem|trzema|troje", 4: "czter(?:y|ej|ech|em|ema)|czworo", 5: "pięć|pięciu|pięcioro",
           6: "sześć|sześciu", 7: "siedem|siedmiu", 8: "osiem|ośmiu", 9: "dziewięć|dziewięciu",
           10: "dziesięć|dziesięciu"},
    "cs": {1: "jeden|jedn(?:a|o|u|oho|é|om|ím)", 2: "dva|dvě|dvou|dvěma", 3: "tři|tří|třem|třemi|třech",
           4: "čtyři|čtyř|čtyřem|čtyřmi|čtyřech", 5: "pět|pěti", 6: "šest|šesti", 7: "sedm|sedmi", 8: "osm|osmi",
           9: "devět|devíti", 10: "deset|deseti|desíti"},
    "tr": {1: "bir", 2: "iki(?:si)?", 3: "üç|üçü", 4: "dört|dördü", 5: "beş|beşi", 6: "altı", 7: "yedi", 8: "sekiz",
           9: "dokuz", 10: "on"},
    "ja": {1: "ひとつ|ひとり", 2: "ふたつ|ふたり", 3: "みっつ", 4: "よっつ", 5: "いつつ", 6: "むっつ", 7: "ななつ",
           8: "やっつ", 9: "ここのつ"},
    "ko": {1: "하나(?!님)|한" + _KOREAN_COUNTER, 2: "둘(?!러)|두" + _KOREAN_COUNTER, 3: "셋|세" + _KOREAN_COUNTER,
           4: "넷|네" + _KOREAN_COUNTER, 5: "다섯", 6: "여섯", 7: "일곱", 8: "여덟", 9: "아홉", 10: "열" + _KOREAN_COUNTER},
}
# only before a multiplier ('ventimila'): alone 'venti' are also the winds
_TENS_IN_WORDS = {
    "it": "venti trenta quaranta cinquanta sessanta settanta ottanta novanta cento",
    "fr": "vingt trente quarante cinquante soixante soixante-dix quatre-vingts? quatre-vingt-dix cent",
    "es": "veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa cien",
    "de": "zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig (?:ein)?hundert",
    "pt": "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem",
    "ru": "двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто сто",
    "uk": "двадцять тридцять сорок п['’ʼ]ятдесят шістдесят сімдесят вісімдесят дев['’ʼ]яносто сто",
    "pl": "dwadzieścia trzydzieści czterdzieści pięćdziesiąt sześćdziesiąt siedemdziesiąt osiemdziesiąt "
          "dziewięćdziesiąt sto",
    "cs": "dvacet třicet čtyřicet padesát šedesát sedmdesát osmdesát devadesát sto",
    "tr": "yirmi otuz kırk elli altmış yetmiş seksen doksan yüz",
}
# thousand, million, billion (10^9), after digits or a number in words: "3 milioni", "10mila", "dieci mila"
_MULTIPLIER_WORDS = {
    "en": ("thousand", "million|mln", "billion|bln"),
    "it": ("mila|mille", "milion[ei]|mln|mio", "miliard[oi]|mld|mrd"),
    "fr": ("mille", "millions?", "milliards?"),
    "es": ("mil", "mill(?:ón|on|ones)", "mil millones"),
    "de": ("(?:ein)?tausend|tsd", "million(?:en)?|mio", "milliarden?|mrd"),
    "pt": ("mil", "milh(?:ão|ões)", "mil milhões|bilh(?:ão|ões)"),
    "ru": ("тысяч[аиуе]?|тыс", r"миллион\w{0,3}|млн", r"миллиард\w{0,3}|млрд"),
    "uk": ("тисяч[аіуе]?|тис", r"мільйон\w{0,3}|млн", r"мільярд\w{0,3}|млрд"),
    "pl": (r"tysi[ąę]c\w{0,3}|tys", r"milion\w{0,3}|mln", r"miliard\w{0,3}|mld"),
    "cs": (r"tisíc\w{0,3}|tis", r"mili[oó]n\w{0,3}", r"miliard\w{0,3}|mld"),
    "tr": ("bin", "milyon", "milyar"), "nl": ("duizend", "miljoen", "miljard"), "hu": ("ezer", "millió", "milliárd"),
    "sv": ("tusen", "miljon(?:er)?", "miljard(?:er)?"), "da": ("tusind", "million(?:er)?", "milliard(?:er)?"),
    "no": ("tusen", "million(?:er)?", "milliard(?:er)?"), "id": ("ribu", "juta", "miliar"),
    "vi": ("nghìn|ngàn", "triệu", "tỷ|tỉ"), "ar": ("ألف|آلاف", "مليون|ملايين", "مليار"),
}
# (not "Chapter 2 Mila's Secret")
_MULTIPLIER = r"[\s-]?(?i:(%s)|(%s)|(%s))(?![\w'’])" % tuple(
    "|".join(words[n] for words in _MULTIPLIER_WORDS.values()) for n in (2, 1, 0))
# (these patterns start at the first digit: from each one of a long row, a translator stuck on "1111..." took minutes)
_MULTIPLIED = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)" + _MULTIPLIER)
_ENGLISH_MIL = re.compile(r"(?<=\d)\s?mil\b", re.I)  # "5 mil" is 5000 in Spanish, five million in an English game
# the Turkish "bin" is a thousand, the German one is "am": "Seit 2019 bin ich hier"
_GERMAN_I, _GERMAN_AM = re.compile(r"\bich\b", re.I), re.compile(r"\bbin\b", re.I)
# the same in ideograms and in Korean, where the digits alone are another number ("1万円" is not 1 yen). Not 兆 and 조,
# which are also "mega" and "team"; nor 万能, 万圣节, 百合, nor the 千 of the Chinese units (50千克 is 50 kg, 5千米 5 km)
_IDEOGRAM_MULTIPLIERS = {"百": 100, "백": 100, "千": 1000, "천": 1000, "万": 10000, "萬": 10000, "만": 10000,
                         "億": 10 ** 8, "亿": 10 ** 8, "억": 10 ** 8}
_IDEOGRAM_GROUP = (r"(?<!\d)\d+(?:[.,]\d{3})*(?:[.,]\d+)?(?:[百백千천][万萬만億亿억]?|[万萬만億亿억])"
                   r"(?![能圣聖合]|(?<=千)(?:克(?!拉)|米(?![ドル国國])|[瓦卡赫焦帕伏]))")
_IDEOGRAM_MULTIPLIED = re.compile(r"(?:%s)+(?:\d{2,4}(?!\d))?" % _IDEOGRAM_GROUP)
_IDEOGRAM_PIECE = re.compile(r"(\d+(?:[.,]\d+)*)([^\d.,]*)")
_IDEOGRAMS = dict({c: n for n, c in enumerate("〇一二三四五六七八九")}, **{
    "零": 0, "两": 2, "兩": 2, "十": 10, "百": 100, "千": 1000, "万": 10000, "萬": 10000, "億": 10 ** 8, "亿": 10 ** 8})
_IDEOGRAM_NUMBER = re.compile(r"(?<![\d数數幾几])[%s]+" % "".join(_IDEOGRAMS))
# words with an ideogram of a number that say no number: a lost digit cannot be there
_NOT_IDEOGRAM_NUMBERS = re.compile("(?<!第)一(?:緒|定|直|般|样|樣|番|切|旦|起|体|體|部|瞬|方|些|下|点|點|边|邊|种|種)|"
                                   "十分(?![後后間间钟鐘以])|十字|(?<![一二三四五六七八九两兩])千万|万一|萬一|統一|"
                                   "统一|唯一|百合|万能|萬能|三角|三日月")
# the same for ordinals ("2nd" -> "secondo"), in all their forms (gender, plural, German cases)
_ORDINALS_IN_WORDS = {
    "it": {1: "prim[oaie]", 2: "second[oaie]", 3: "terz[oaie]", 4: "quart[oaie]", 5: "quint[oaie]", 6: "sest[oaie]",
           7: "settim[oaie]", 8: "ottav[oaie]", 9: "non[oaie]", 10: "decim[oaie]"},
    "en": {1: "first", 2: "seconds?", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth",
           9: "ninth", 10: "tenth"},
    "fr": {1: "premi(?:er|\u00e8re)s?", 2: "deuxi\u00e8mes?|seconde?s?", 3: "troisi\u00e8mes?", 4: "quatri\u00e8mes?",
           5: "cinqui\u00e8mes?", 6: "sixi\u00e8mes?", 7: "septi\u00e8mes?", 8: "huiti\u00e8mes?", 9: "neuvi\u00e8mes?",
           10: "dixi\u00e8mes?"},
    "es": {1: "primer(?:[oa]s?)?", 2: "segund[oa]s?", 3: "tercer(?:[oa]s?)?", 4: "cuart[oa]s?", 5: "quint[oa]s?",
           6: "sext[oa]s?", 7: "s\u00e9ptim[oa]s?", 8: "octav[oa]s?", 9: "noven[oa]s?", 10: "d\u00e9cim[oa]s?"},
    "de": {1: "erste[nrsm]?", 2: "zweite[nrsm]?", 3: "dritte[nrsm]?", 4: "vierte[nrsm]?", 5: "f\u00fcnfte[nrsm]?",
           6: "sechste[nrsm]?", 7: "sieb(?:en)?te[nrsm]?", 8: "achte[nrsm]?", 9: "neunte[nrsm]?", 10: "zehnte[nrsm]?"},
    "pt": {1: "primeir[oa]s?", 2: "segund[oa]s?", 3: "terceir[oa]s?", 4: "quart[oa]s?", 5: "quint[oa]s?",
           6: "sext[oa]s?", 7: "s\u00e9tim[oa]s?", 8: "oitav[oa]s?", 9: "non[oa]s?", 10: "d\u00e9cim[oa]s?"},
    "ru": {n: word + "(?:ый|ий|ой|ая|ое|ые|ого|ому|ым|ом|ых|ую|ыми)" for n, word in enumerate(
        "перв втор - четв[её]рт пят шест седьм восьм девят десят".split(), 1)},
    "uk": {n: word + "(?:ий|а|е|і|ого|ої|ому|ій|им|ою|их|у|ими)" for n, word in enumerate(
        "перш друг - четверт п['’ʼ]ят шост сьом восьм дев['’ʼ]ят десят".split(), 1)},
    "pl": {n: word + "(?:[yiaeą]|i?ego|i?ej|i?emu|[yi]m|[yi]ch|[yi]mi|ie)" for n, word in enumerate(
        "pierwsz drug trzeci? czwart piąt szóst siódm ósm dziewiąt dziesiąt".split(), 1)},
    "cs": {n: word + "(?:[ýáéíou]|[éí]ho|[éí]mu|ém|[ýí]m|[ýí]ch|ou|[ýí]mi)" for n, word in enumerate(
        "prvn druh třet čtvrt pát šest sedm osm devát desát".split(), 1)},
    "tr": {n: word + r"\w{0,4}" for n, word in enumerate(
        "(?:birinci|ilk) ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci dokuzuncu onuncu".split(), 1)},
    "ja": {1: "初日|第一"}, "zh": {1: "首日|第一"}, "ko": {1: "첫"},
}
_ORDINALS_IN_WORDS["ru"][3] = "трет(?:ий|ь(?:я|е|и|его|ей|ему|им|ем|их|ю|ими))"
_ORDINALS_IN_WORDS["uk"][3] = "трет(?:ій|я|є|і|ього|ьої|ьому|ім|ьою|іх|ю|іми)"
_ORDINAL = re.compile(r"(?<![\d.,])(\d+)(?:st|nd|rd|th|\u00b0|\u00ba|\u00aa|er|\u00e8re|e|\u00e8me"
                      r"|-(?:й|я|е|го))(?!\w)", re.I)
# a digit that says a place in a sequence, not how many: "Day 1" ("Primo giorno"), "1日目", "第3章", "2층"
_PLACE = re.compile(r"(?:\b(?:%s)\s#?|第\s?|제\s?)(\d+)(?!\d|[.,:/-]\d|\s?%%)"
                    r"|(?<![\d.,])(\d+)(?:.?目|階|楼|樓|층|번째|일차)" % "|".join((
    "day|night|week|month|year|chapter|act|part|level|floor|stage|phase|round|season|episode|wave|world|mission",
    "giorno|notte|settimana|capitolo|atto|parte|livello|piano|fase|ondata|episodio|stagione|missione",
    "jour|nuit|chapitre|acte|partie|niveau|étage|vague|épisode|saison|día|noche|capítulo|acto|nivel|piso|oleada",
    "dia|noite|ato|nível|andar|onda|tag|nacht|kapitel|akt|teil|stufe|etage|welle|runde|folge",
    "день|ночь|глава|акт|часть|уровень|этаж|волна|раунд|ніч|розділ|частина|рівень|поверх|хвиля",
    "dzień|noc|rozdział|część|poziom|piętro|fala|runda|den|kapitola|část|úroveň|patro|vlna")), re.I)
# times: with am/pm ('8pm', '8:30 a.m.'), with the minutes ('20:00', '20h30') or in words; a number alone is not a time
_NOON = r"\b(?:mezzogiorno|noon|midday|midi|mediod\u00eda|mittags?|meio-dia)\b"
_MIDNIGHT = r"\b(?:mezzanotte|midnight|minuit|medianoche|mitternacht|meia-noite)\b"
_TIME = re.compile(r"(?<!\d)(?<!\d[.,:])(?:(1[0-2]|0?[1-9])(?:[:.]([0-5]\d))?\s?([ap])\.?\s?m\b"
                   r"|([01]?\d|2[0-4])[:h]([0-5]\d)(?![.,:]?\d))|(%s)|%s" % (_NOON, _MIDNIGHT), re.I)
_TIME_RANGE = re.compile(r"(?<!\d)(?<!\d[.,:])((1[0-2]|0?[1-9])(?:[:.][0-5]\d)?)"
                         r"(\s?(?:[-\u2013\u2014]|to|and|until|till)\s?)"
                         r"(?=(1[0-2]|0?[1-9])(?:[:.][0-5]\d)?\s?([ap])\.?\s?m\b)", re.I)
_DAY_PART = re.compile(r"\b(?:[ap]\.?\s?m|mattin[ao]|pomeriggio|sera|notte|morning|afternoon|evening|night|matin|"
                       r"apr\u00e8s-midi|soir|nuit|ma\u00f1ana|tarde|noche|morgens?|vormittags?|nachmittags?|abends?|"
                       r"nachts?|manh\u00e3|noite)\b", re.I)
_ALWAYS_OPEN = re.compile(r"(?<!\d)24\s?/\s?7(?!\d)")
_24_OR_7 = re.compile(r"(?<!\d)(?<!\d[.,:])(?:24|7)(?![.,:]?\d|\s?%)")


_ENGLISH_VALUE_WORDS = dict({w: n for n, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split(), 1)}, **{w: 10 * n for n, w in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety hundred".split(), 2)}, **{
    "twice": 2, "double": 2, "doubles": 2, "pair": 2, "thrice": 3, "triple": 3, "dozen": 12,
    "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9})
_ENGLISH_NUMBER = re.compile(r"(?<!\d)(?<!\d[\s-])\b(?:%s)\b" % "|".join(_ENGLISH_VALUE_WORDS), re.I)
# accented letters of each target language: an accented Latin letter that does not belong to this language (and is
# not in the original) comes from a copied official translation ('crânio' from Portuguese)
_LANGUAGE_LETTERS = {"it": set("àèéìíîòóùúÀÈÉÌÍÎÒÓÙÚ")}


def _with_half(m):
    """In a range the first time takes am/pm from the second: '8 to 10pm' -> '8pm to 10pm', '11-1pm' -> '11am-1pm'."""
    half = m.group(5).lower()
    if int(m.group(2)) % 12 > int(m.group(4)) % 12:
        half = "a" if half == "p" else "p"
    return "%s%sm%s" % (m.group(1), half, m.group(3))


def _without_times(text, other):
    """The two texts without the times of the first that the second has too, even if written in another way: '8pm' ->
    '20:00', '20.00', '20h', 'alle 20', '8:00 di sera'; '12am' -> 'mezzanotte'; 'noon' -> '12:00'; '8:00' -> 'alle 8'.
    A time that is not there, or is a different one ('8pm' -> '8:00'), stays."""
    start = r"(?<!\d)(?<!\d[.,:])"
    for m in _TIME.finditer(text):
        hour_12, minutes_12, half, hour_24, minutes_24, noon = m.groups()
        if hour_12:
            hour = int(hour_12) % 12 + (12 if half.lower() == "p" else 0)
        else:
            hour = int(hour_24) % 24 if hour_24 else 12 if noon else 0
        minutes = minutes_12 or minutes_24 or "00"
        with_minutes = r"\s?[:.h]\s?" + minutes
        hours = "0?%d" % hour if hour else "(?:00?|24)"
        # not a part of another number, a percentage or a time of the other half of the day
        end = r"(?![.,:]?\d|\s?%%|\s?%s\.?\s?m\b)" % ("a" if hour >= 12 else "p")
        forms = [start + hours + with_minutes + end]  # before the hour alone: '20 danni alle 20:00'
        if hour_12 and _DAY_PART.search(other):
            forms.append(start + "0?%d" % int(hour_12) + with_minutes + end)
        if minutes == "00":
            forms.append(start + hours + end)
            if hour in (0, 12):
                forms.insert(0, _NOON if hour else _MIDNIGHT)
        found = next(filter(None, (re.search(form, other, re.I) for form in forms)), None)
        if found:  # spaces in their place: the positions of the other times do not change
            text = text[:m.start()] + " " * len(m.group()) + text[m.end():]
            other = other[:found.start()] + " " * len(found.group()) + other[found.end():]
    return text, other


def _value(parts, tens, thousands):
    """The value of a number in words from those of its words: [5, 1000, 3, 100] = 5300. The parts from 'tens' up
    multiply what comes before them, those from 'thousands' up all of it."""
    total = group = last = 0
    for v in parts:
        if v >= thousands:
            total, group, last = total + (group + last or 1) * v, 0, 0
        elif v >= tens:
            group, last = group + (last or 1) * v, 0
        else:  # "twenty five", but 二〇二七 digit by digit
            last = last * 10 + v if tens == 10 else last + v
    return total + group + last


def _english_values(text):
    """The numbers in words of an English text: "ten thousand" = 10000, "two, three" = 2 and 3."""
    output, parts, end = collections.Counter(), [], 0
    for m in _ENGLISH_NUMBER.finditer(text):
        v, last = _ENGLISH_VALUE_WORDS[m.group().lower()], parts[-1] if parts else 0
        if parts and (v in (100, 1000, 10 ** 6, 10 ** 9) and last < v or last >= 100 and v < last or
                      20 <= last < 100 and v < 10) and re.fullmatch(r"[\s-]+(?:and\s+)?", text[end:m.start()]):
            parts.append(v)
        else:
            if parts:
                output[_value(parts, 100, 1000)] += 1
            parts = [v]
        end = m.end()
    if parts:
        output[_value(parts, 100, 1000)] += 1
    return output


def _ideogram_values(text):
    """The numbers in ideograms of a text: 三百 = 300, 二〇二七 = 2027. Many of them say no number (一緒, 千夏)."""
    output = collections.Counter()
    for run in _IDEOGRAM_NUMBER.findall(text):
        parts = [_IDEOGRAMS[c] for c in run]
        output[_value(parts, 10, 10000)] += 1
        if len(parts) == 2 and max(parts) < 10:  # 二三日: two or three days
            output.update(parts)
    return output


def _occurrences(words, text, lang="en"):
    if not words:
        return 0
    return len(re.findall(words if lang in ("ja", "zh", "ko") else r"(?<!\w)(?:%s)(?!\w)" % words, text, re.I))


def _spelled(n, lang):
    """The words of a language for a number (a pattern), or None: from 1 to 10, and up to 100 thousands or millions."""
    small = _NUMBERS_IN_WORDS[lang]
    if n < 1000:
        return small.get(n)
    for value, words in zip((10 ** 9, 10 ** 6, 1000), reversed(_MULTIPLIER_WORDS.get(lang, ()))):
        if n % value == 0:
            n //= value
            tens = _TENS_IN_WORDS[lang].split()
            before = small.get(n) if n <= 10 else tens[n // 10 - 2] if n <= 100 and n % 10 == 0 else None
            return r"(?:%s)[\s-]?(?:%s)" % (before, words) if before and n > 1 else words if n == 1 else None
    return None


def _in_words(n, text, lang):
    """How many times a text says a number in words."""
    if lang == "en":
        return _english_values(text)[n]
    ideograms = _ideogram_values(text)[n] if lang in ("ja", "zh", "ko") else 0
    return ideograms + _occurrences(_spelled(n, lang), text, lang)


def _numbers_in_words(o, t, dest_lang):
    """True if the difference in numbers between original and translation is explained by times written in another way
    ('8pm' -> '20:00', see _without_times) or by numbers written in words:
    - a digit missing from the translation is there as a word ('1 or more' -> 'uno o piu''), counting only the words
      beyond those that translate words of the original ('twice' -> 'due volte' does not count for a '2');
    - an extra digit in the translation translates a number in words of the original ('restore one' -> 'ripristina
      1', 第五章 -> 'Capitolo 5'). The words of the original are never required: 一緒 is 'together';
    - the same for ordinals, only where the digit is one or says a place ('2nd anniversary' -> 'secondo anniversario',
      'Day 1' -> 'Primo giorno', 'Third floor' -> '3\u00b0 piano'; not 'Wait 2 minutes' -> 'Aspetta un secondo');
    - in a language whose words are not known here, a number from 1 to 10 is missing and nothing else is wrong."""
    if _ALWAYS_OPEN.search(o) and re.search(r"(?<!\d)24(?!\d)", t):  # '24 ore su 24, 7 giorni su 7'
        o, t = _ALWAYS_OPEN.sub(" ", o), _24_OR_7.sub(" ", t)
    o, t = (_TIME_RANGE.sub(_with_half, x) for x in (o, t))
    o, t = _without_times(o, t)
    t, o = _without_times(t, o)
    no, nt = collections.Counter(_numbers(o)), collections.Counter(_numbers(t))
    missing, additional = no - nt, nt - no
    if not all(number.isdigit() and len(number) < 30 for number in [*missing, *additional]):  # '2.5': no words for it
        return False
    places_o, places_t = (collections.Counter(_ORDINAL.findall(x) + ["".join(p) for p in _PLACE.findall(x)])
                          for x in (o, t))
    ideograms = bool(re.search("[぀-ヿ一-鿿]", o))  # the languages that the original can be written in
    sources = ["en"] + (["ru", "uk"] if re.search("[Ѐ-ӿ]", o) else ["ko"] if re.search("[가-힣]", o) else [])

    def said(n, languages):
        return max(_in_words(n, o, x) for x in languages)

    def said_place(n, languages):
        return max(_occurrences(_ORDINALS_IN_WORDS[x].get(n), o, x) for x in languages)
    for number, count in additional.items():
        n, languages = int(number), sources + ["ja"] if ideograms else sources
        if said(n, languages) + min(places_t[number], said_place(n, languages)) < count:
            return False
    lang = dest_lang.split("-")[0]
    if lang in ("ja", "zh"):
        o, t = (_NOT_IDEOGRAM_NUMBERS.sub(" ", x) for x in (o, t))
    for number, count in missing.items():
        n = int(number)
        if lang not in _NUMBERS_IN_WORDS:
            return not additional and sum(missing.values()) == 1 and 1 <= n <= 10 and bool(re.search(
                _ALONE % number, o, re.I))
        already = said(n, sources + [lang] if ideograms and lang in ("ja", "zh") else sources)
        if n == 1 and lang not in ("ru", "uk", "pl", "cs"):  # 'a'/'an' are translated 'un'/'una'
            already += len(re.findall(r"\b(?:a|an)\b", o, re.I))
        found = max(0, _in_words(n, t, lang) - already)
        place = _occurrences(_ORDINALS_IN_WORDS[lang].get(n), t, lang) - said_place(n, sources)
        if found + max(0, min(place, places_o[number])) < count:
            return False
    return True


_BROKEN_TOKEN = re.compile(r"\[\[?\s*(\d{1,2})\s*[\]\u3015\u3011]{0,2}")
_QUOTES = "\"'\u201c\u201d\u2018\u2019\u00ab\u00bb\u201e\u300c\u300e"
_DOUBLE_QUOTES = "\"\u201c\u201d\u201e\u00ab\u00bb\u300c\u300d\u300e\u300f"
_THOUSANDS = re.compile(r"(?<=\d)[.,\u00a0\u202f ](?=\d{3}(?!\d))")


# "50k", "1.5M", "2B": thousands, millions, billions (M and B only uppercase: "5m" is meters or minutes)
_NUMBER_SUFFIX = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s?([kK]|M|B)(?![A-Za-z])")
_DIGIT, _OTHER_DIGIT = re.compile(r"\d"), re.compile(r"(?![0-9])\d")
# a digit that can be a word in the translation: not a part of "+5", "5%", "$5", "v1.5", "5:30", "x2"
_ALONE = r"(?<![A-Za-z\d.,:/+\-#$€£¥×])%s(?![A-Za-z\d%%°$€£¥×/]|[.,:/-]\d|\s?[%%×]|\s?[ap]\.?\s?m\b)"
# a number as it is written, with what multiplies it
_WRITTEN = re.compile(r"%s|\d+(?:[.,\u00a0\u202f ]\d+)*(?:\s?(?:[kK]|M|B)(?![A-Za-z])|%s)?" % (
    _IDEOGRAM_MULTIPLIED.pattern, _MULTIPLIER))
_BY_SUFFIX = {"k": 1e3, "K": 1e3, "M": 1e6, "B": 1e9}


def _times(number, multiplier):
    v = round(float(number) * multiplier, 6)  # (2.3 * 1e6 = 2299999.9999999995)
    return str(int(v)) if v.is_integer() else repr(v)


def _with_suffix(m):
    return _times(m.group(1), _BY_SUFFIX[m.group(2)])


def _with_multiplier(m):
    return _times(m.group(1), 10 ** (9 if m.group(2) else 6 if m.group(3) else 3))


def _with_ideograms(m):
    """1万5千 -> 15000, 1.5万 -> 15000, 3千万 -> 30000000."""
    total = 0.0
    for digits, multipliers in _IDEOGRAM_PIECE.findall(m.group()):
        value = float(_THOUSANDS.sub("", digits).replace(",", "."))
        for c in multipliers:
            value *= _IDEOGRAM_MULTIPLIERS[c]
        total += value
    return _times(total, 1)


def _without_german_am(text):
    return _GERMAN_AM.sub(" ", text) if _GERMAN_I.search(text) else text


def _in_digits(text):
    """A text with the digits of every script as the usual ones ("\uff11\uff10" -> "10") and the ideograms after them
    worked out ("1万" -> "10000")."""
    text = _without_german_am(text)
    if text.isascii():
        return text
    return _IDEOGRAM_MULTIPLIED.sub(_with_ideograms, _OTHER_DIGIT.sub(lambda m: str(int(m.group())), text))


def _numbers(text):
    """The numbers of a text as values comparable across languages: digits of every script ("\uff11\uff10" = 10),
    without thousands separators ("1.000", "1,000", "1 000" = 1000), decimal comma as a point, "50k", "50 mila" and
    "5万" = 50000."""
    t = re.sub(r"(?<=\d),(?=\d)", ".", _THOUSANDS.sub("", _in_digits(text)))
    t = _NUMBER_SUFFIX.sub(_with_suffix, _MULTIPLIED.sub(_with_multiplier, t))
    return sorted(re.findall(r"\d+(?:\.\d+)?", t))


def same_numbers(original, translated, dest_lang):
    """True if a translation has the numbers of its original, also written in another way."""
    if not _DIGIT.search(original) and not _DIGIT.search(translated):
        return True
    o, t = _in_digits(original), _in_digits(translated)
    if sorted(re.findall(r"\d+", o)) == sorted(re.findall(r"\d+", t)):
        lang = dest_lang.split("-")[0]  # "3 million" -> "3": the digits are not enough
        if not (_MULTIPLIED.search(o) and (lang in _MULTIPLIER_WORDS or lang in _NUMBERS_IN_WORDS)):
            return True
    values = _numbers(t)
    return values in (_numbers(o), _numbers(_ENGLISH_MIL.sub(" million", o))) or _numbers_in_words(o, t, dest_lang)


def numbers_difference(original, translated):
    """(absent, additional): the numbers of the original that are not in the translation and the extra ones (as values:
    "50k" and "50.000" are the same number), written as in the texts."""
    def values(text):
        output = collections.Counter()
        for m in _WRITTEN.finditer(_without_german_am(text)):
            for v in _numbers(m.group()):
                output[(v, m.group())] += 1
        return output
    o, t = values(original), values(translated)
    vo = collections.Counter(v for v, _ in o.elements())
    vt = collections.Counter(v for v, _ in t.elements())
    absent = [s for (v, s) in o if v in vo - vt]
    additional = [s for (v, s) in t if v in vt - vo]
    return absent, additional


def _same_quote(original, translated):
    """A line of dialogue split into sentences leaves a quote alone: open in the first one, closed in the last one.
    The model completes the pair or drops the one left: here the translation gets back only the original's."""
    if sum(map(original.count, _DOUBLE_QUOTES)) != 1 or len(translated) < 2:
        return translated
    quotes = sum(map(translated.count, _DOUBLE_QUOTES))
    opened = original[0] in _DOUBLE_QUOTES
    closed = original[-1] in _DOUBLE_QUOTES and not original[-2:-1].isdigit()  # 12": inches
    pair = quotes == 2 and translated[0] in _DOUBLE_QUOTES and translated[-1] in _DOUBLE_QUOTES
    if opened:
        return translated[:-1].rstrip() if pair else original[0] + translated if not quotes else translated
    if closed:
        return translated[1:].lstrip() if pair else translated + original[-1] if not quotes else translated
    return translated


def _weight(text):
    """Visual length: a Chinese, Japanese or Korean character is worth about two and a half letters."""
    from .text import _CJK
    return len(text) + 1.5 * len(_CJK.findall(text))
_REPETITION = re.compile(r"(\b\S+\b)(?:\W+\1\b){3,}", re.I)


def translation_problems(original, translated, dest_lang="it"):
    """List of the reasons to reject a translation of the local model (empty = good)."""
    from .text import _TOKEN
    problems = []
    if not translated.strip():
        return ["empty"]
    if "\n" in translated and "\n" not in original:
        problems.append("line break added")
    elif translated.count("\n") != original.count("\n"):  # more or fewer lines: the label overflows its space
        problems.append("different line breaks")
    if _PREAMBLE.match(translated) and not _PREAMBLE.match(original):
        problems.append("surrounding text")
    if _REFUSAL.match(translated) and not _REFUSAL.match(original):
        problems.append("model refusal")
    if dest_lang.split("-")[0] not in ("ru", "uk", "ja", "zh", "ko", "bg") and \
            _OTHER_SCRIPT.search(translated) and not _OTHER_SCRIPT.search(original):
        problems.append("wrong script")
    lo, lt = _weight(original), _weight(translated)
    if lt > 2.5 * lo + 15 or (lo > 20 and lt < 0.3 * lo) or (lo > 80 and lt < 0.5 * lo):
        problems.append("abnormal length")
    if _REPETITION.search(translated) and not _REPETITION.search(original):
        problems.append("ripetizioni")
    if translated.strip() == original.strip() and len(_ENGLISH_WORDS.findall(original)) >= 2:
        problems.append("not translated")
    o, t = _TOKEN.sub(" ", original), _TOKEN.sub(" ", translated)  # the digits of the [[0]] codes are not numbers
    if not same_numbers(o, t, dest_lang):
        problems.append("different numbers")
    if collections.Counter(_TOKEN.findall(original)) != collections.Counter(_TOKEN.findall(translated)):
        problems.append("placeholders")
    own_letters = _LANGUAGE_LETTERS.get(dest_lang.split("-")[0])
    if own_letters and any(c not in own_letters and c not in original and c.isalpha() and not c.isascii()
                       and unicodedata.normalize("NFKD", c)[0].isascii() for c in translated):
        problems.append("letters from another language")
    if vulgar.invented(original, translated, dest_lang):
        problems.append("vulgar word")
    return problems


class _SlowLine(Exception):
    """A single line went over the maximum time, but the server is alive: that line stays untranslated."""


def _unchanged(original, translated):
    def norm(x):
        return re.sub(r"[\s.!?\u2026]+$", "", x.strip()).casefold()
    return norm(original) == norm(translated)


def seed_for(text, number):
    """The seed of attempt 'number' for a text: always the same for the same pair (even from one run to the next:
    no Python hash(), which changes at every run), different from one attempt to the next and never equal to those
    of the first round (Local.ATTEMPTS: 42, 7, 11)."""
    return zlib.crc32(("%d\x00%s" % (number, text)).encode("utf-8")) % 2_000_000_000 + 100


NOT_INSTALLED = ("The local translator is not installed: choose 'Local translator (on your PC)' and press 'Install...' "
                 "next to it.")
INSTALL_COMMAND = "python -I smith.py local --install 7b (or 1.8b)"


class Local(Backend):
    """Translator on the user's PC: Ollama + Hy-MT3. No quota and no blocks: it goes at the pace of the graphics
    card. One request per line (the models expect one text at a time), with checks on
    every answer and a second attempt with different parameters; the lines that do not pass the checks stay
    untranslated (Project retries them right away in another round: see 'rounds' in translate_lines). The server
    starts at the first line and is closed with close()."""

    name = "local"
    limited = False
    uses_context = True  # accepts for each line the key and the game's official translations (see Project)
    # accepts for each line the round (see translate_lines): an already rejected text changes seeds
    varying_seeds = True
    max_texts = 40
    max_chars = 8000
    NUM_CTX = 2048
    ATTEMPTS = ((0.0, 42), (0.3, 7), (0.6, 11))  # first round; the third only for texts rejected twice
    # from the second round (text already rejected, in this run or an earlier one): new seeds at every round (seed_for)
    # and higher temperatures. At temperature 0 the seed does not matter: the same question would give the same answer
    ROUND_TEMPERATURES = (0.3, 0.6, 0.9)

    def __init__(self, model="7b", log=print, server=None, parallel=None):
        from . import ollama
        if model not in ollama.MODELS:
            model = ollama.FAST[0]
        self.key = model
        self.model = ollama.MODELS[model]["name"]
        self.log = log
        self._server = server
        self._owned = server is None
        self._ready = False
        self.token, self.seconds, self.lines_done = 0, 0.0, 0
        self.lines_elapsed = 0.0  # real seconds spent translating (without startup): for the estimate
        self.units_done = 0.0  # ...and the work done in them (ollama.units)
        self._warned_slow = False
        # lines translated together: with PatchSmith's server as many as the model on the graphics card can handle;
        # with a server given from outside (tests) one at a time, unless told otherwise
        self.parallel = max(1, parallel or (ollama.MODELS[model].get("parallel", 1) if server is None else 1))
        self._lock = threading.Lock()
        # {text: (translation, problems)}: the best proposal for the texts rejected by the checks. Only if it is a
        # dictionary (the live translator, xunity_service, prepares it to answer XUnity anyway)
        self.rejects = None

    def pause(self):
        return None

    def requests(self, texts):
        return [len(t) for t in texts]

    def estimate(self, chars_per_request):
        """Expected seconds: startup (detection of the graphics card and loading of the model) plus the texts, at the
        pace measured on this PC: with the first lines or, before them, in the last translation (see ollama.pace)."""
        from . import ollama
        if self.lines_done >= 10:
            return self.lines_elapsed / self.units_done * sum(ollama.units(c) for c in chars_per_request)
        return ollama.expected_seconds(self.key, chars_per_request, ready=self._ready)

    def _ensure_server(self):
        from . import ollama
        if self._ready:
            return
        if self._server is None:
            if not ollama.installed():
                raise BackendError(NOT_INSTALLED, "TRANSLATOR_MISSING", command=INSTALL_COMMAND)
            if not ollama.model_present(self.key):
                raise BackendError("The %s model is not downloaded: press 'Install...' next to the local translator."
                                    % ollama.MODELS[self.key]["label"], "TRANSLATOR_MISSING",
                                    command="python -I smith.py local --install %s" % self.key)
            self._server = ollama.Server(self.log, parallel=self.parallel)
        try:
            self._server.launch()
            self.log("    Local translator: loading the model into the graphics card (the first time it can take a "
                     "minute)...")
            self.log(DETAIL + "    (model %s)" % self.model)
            self._server.call("/api/generate", {"model": self.model, "keep_alive": "30m"}, timeout=600)
            loaded = self._server.call("/api/ps").get("models", [])
        except ollama.LocalError as e:
            raise BackendError(str(e)) from None
        except urllib.error.HTTPError as e:
            raise BackendError(self._explain(e)) from None
        except (OSError, ValueError) as e:
            raise BackendError("The local translator is not responding (%s)." % type(e).__name__) from None
        if hasattr(self._server, "cards"):  # (for the report: which card and library were used)
            self.log(DETAIL + "    Graphics cards seen by the local translator: %s"
                     % (", ".join(self._server.cards()) or "none"))
        for m in loaded:
            if m.get("name") == self.model and m.get("size"):
                quota = m.get("size_vram", 0) / m["size"]
                self.log((DETAIL if quota > 0.95 else "") +  # fully ready: detail; otherwise the warning is shown
                         "    Local translator ready: %.0f%% of the model in the graphics card%s" % (
                    100 * quota, "" if quota > 0.95 else (" (the rest in memory: slower)" if quota > 0 else
                                                         " - WARNING: using only the processor, much slower: check the "
                                                         "graphics card driver")))
        self._ready = True

    def _explain(self, e):
        body = _read_error(e).decode("utf-8", "replace").lower()
        if e.code == 404 or "not found" in body:
            return "The %s model is not downloaded: press 'Install' next to the local translator." % self.model
        if "memory" in body or "out of memory" in body:
            return ("Insufficient memory for the local translator: close the game and other heavy programs, or choose "
                    "the Fast model.")
        if any(library in body for library in ("cuda", "vulkan", "rocm")):  # (NVIDIA; AMD and Intel; AMD)
            return "Graphics card error: update the graphics card driver and try again."
        return "The local translator encountered an error (HTTP %d)." % e.code

    @staticmethod
    def _english_name(code):
        return ENGLISH_NAMES.get(code, ENGLISH_NAMES.get(code.split("-")[0], code))

    def _context_text(self, context, dest_lang):
        """The prompt's context lines for one line (empty if there is no context: prompt as before)."""
        if not context:
            return ""
        lines = ""
        key = (context.get("key") or "").replace("\n", " ").strip()[:80]
        if key:
            lines += KEY_CONTEXT % key
        references = [(c, t.replace("\n", " ").strip()) for c, t in (context.get("references") or {}).items()
                       if t and t.strip()]
        if references:
            lines += REFERENCES_CONTEXT % (self._english_name(dest_lang), "; ".join(
                "%s: %s" % (self._english_name(c), t) for c, t in references))
        do_not_use = "".join(c for c in dict.fromkeys(context.get("do_not_use") or "") if not c.isspace())
        if do_not_use:
            lines += CHARS_FIX % " ".join(do_not_use)
        if context.get("glossary"):
            lines += GLOSSARY_CONTEXT % "; ".join("%s = %s" % x for x in context["glossary"].items())
        if context.get("listener"):
            lines += PROMPT_LISTENER % context["listener"]
        if context.get("speaker"):
            lines += PROMPT_SPEAKER % context["speaker"]
        width = context.get("width")
        if isinstance(width, int) and width > 0:  # (only when a label is requested shorter)
            lines += (ROOM_CONTEXT if context.get("sentence") else WIDTH_CONTEXT) % (
                self._english_name(dest_lang), width)
        return lines

    @staticmethod
    def _tasks_hy(context):
        """What Hy-MT3 is asked besides translating. With these the request has titles (PROMPT_HY_TASKS)."""
        tasks, width = [], context.get("width")
        if isinstance(width, int) and width > 0:
            tasks.append((PROMPT_HY_ROOM if context.get("sentence") else PROMPT_HY_LENGTH) % width)
        do_not_use = "".join(c for c in dict.fromkeys(context.get("do_not_use") or "") if not c.isspace())
        if do_not_use:
            tasks.append((CHARS_FIX % " ".join(do_not_use)).strip())
        return tasks

    def _prompt_hy(self, text, dest_lang, context):
        """The request for Hy-MT3 (see PROMPT_HY), with what the context has for it: the terms of the glossary, the
        maximum length and the characters that the game's font does not have."""
        tl, tasks = self._english_name(dest_lang), self._tasks_hy(context)
        terms = "\n".join(PROMPT_HY_TERM % x for x in (context.get("glossary") or {}).items())
        if context.get("style"):
            prompt = PROMPT_HY_STYLE.format(tl=tl, text=text, style=context["style"])
        else:
            prompt = PROMPT_HY.format(tl=tl, text=text) if not tasks else PROMPT_HY_TASKS.format(
                tl=tl, text=text, tasks="\n".join("%d. %s" % x for x in enumerate(tasks, 1)), last=len(tasks) + 1)
        return TURN_HY[self.key] % ((PROMPT_HY_TERMS % terms if terms else "") + prompt)

    def _attempts(self, text, round_):
        """[(temperature, seed)] of the attempts for a text: at the first round (0) the fixed ones; from the others,
        seeds derived from the text and the attempt number (seed_for), so every round asks new questions even from
        one run to the next (Project remembers the rounds done in memory/<game>.problemi.json)."""
        if not round_:
            return list(self.ATTEMPTS)
        n = len(self.ROUND_TEMPERATURES)
        return [(t, seed_for(text, round_ * n + i)) for i, t in enumerate(self.ROUND_TEMPERATURES)]

    def other_model(self):
        """A local translator with the other model (Fast <-> Quality), if it is downloaded, for the texts this one
        rejected; None if there is none. This translator's model leaves the graphics card (and, if the server is
        PatchSmith's, the server closes: the new translator starts one with the parameters of its model)."""
        from . import ollama
        other = ollama.fast_model() if self.key in ollama.QUALITY else ollama.quality_model()
        try:
            if not ollama.model_present(other):
                return None
        except (OSError, KeyError):
            return None
        if self._owned:
            self.close()
            return Local(other, log=self.log)
        if self._server is not None and self._ready:  # server given from outside (the tests): it stays on
            try:
                self._server.call("/api/generate", {"model": self.model, "keep_alive": 0}, timeout=30)
            except (OSError, ValueError):
                pass
        self._ready = False
        return Local(other, log=self.log, server=self._server, parallel=self.parallel)

    def _chat(self, text, origin, dest_lang, temperature, seed, num_predict, context=None, fix=""):
        options = {"temperature": temperature, "seed": seed, "num_ctx": self.NUM_CTX, "num_predict": num_predict}
        data = {"model": self.model, "stream": False, "keep_alive": "30m", "options": options}
        tl = self._english_name(dest_lang)
        if self.key in TURN_HY:
            path = "/api/generate"
            data.update(raw=True, prompt=self._prompt_hy(text, dest_lang, context or {}))
            options.update(top_k=20, top_p=0.6, repeat_penalty=1.05)
        else:
            path = "/api/chat"
            data["messages"] = [{"role": "user", "content": PROMPT_TRANSLATEGEMMA.format(
                sl=self._english_name(origin), sc=origin, tl=tl, tc=TRANSLATEGEMMA_CODES.get(dest_lang, dest_lang),
                context=self._context_text(context, dest_lang) + fix, text=text)}]
            options.update(top_k=64, top_p=0.95)
        try:  # maximum time in proportion to how much it can write (even at 2-3 words a second)
            response = self._server.call(path, data, timeout=120 + num_predict // 2)
        except urllib.error.HTTPError as e:
            raise BackendError(self._explain(e)) from None
        except (OSError, ValueError) as e:
            timed_out = isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)
            if timed_out and self._alive():
                raise _SlowLine() from None
            raise BackendError("The local translator is not responding (%s): try again." % type(e).__name__) from None
        with self._lock:
            self.token += response.get("eval_count", 0)
            self.seconds += response.get("eval_duration", 0) / 1e9
        used = response.get("prompt_eval_count", 0) + response.get("eval_count", 0)
        content = response.get("response") or (response.get("message") or {}).get("content", "")
        return content, response.get("done_reason"), used

    def _alive(self):
        try:
            self._server.call("/api/version", timeout=10)
            return True
        except (OSError, ValueError):
            return False

    def _clean(self, translated, original, dest_lang="it"):
        """Removes what the model adds on its own: quotes, notes in parentheses, several alternative translations
        for a name, final period or ellipsis where the original has none; lowercase initial like the original."""
        t = _CONTROL_CHARS.sub("", translated).strip()
        o = original.strip()
        from .language import lower
        from .text import _CJK, _TOKEN
        valid_spots = {int(n) for n in _TOKEN.findall(o)}
        if valid_spots:
            # placeholders damaged by the model ('[[4]Spine', '[0]Colpo', '[[2]〕'): they are restored, if the number
            # is one of those of the original and the original does not have that spelling on its own
            rest = _TOKEN.sub(" ", o)  # the original without the correct placeholders

            def repair(m):
                n = int(m.group(1))
                return "[[%d]]" % n if n in valid_spots and m.group(0).strip() not in rest else m.group(0)
            t = _BROKEN_TOKEN.sub(repair, t)
            if ">" not in o:  # "[[2]]>Bollente[[3]]", as if they were tags
                t = re.sub(r"(\]\])>", r"\1", t)
        if "\n" not in o:  # line breaks added by the model (e.g. before each button code): spaces
            t = re.sub(r"[ \t]*\n+[ \t]*", " ", t)
        for open_quote, close_quote in ('""', "''", "\u201c\u201d", "\u00ab\u00bb", "\u300c\u300d", "\u300e\u300f"):
            if len(t) > 1 and t[0] == open_quote and t[-1] == close_quote and o[:1] not in _QUOTES:
                t = t[1:-1].strip()
        if "(" not in o and "\uff08" not in o:  # "corna (di cervo, alce, ecc.)", "punti esperienza (EP)"
            t = re.sub(r"\s*[(\uff08][^()\uff08\uff09\n]{1,40}[)\uff09]", "", t).strip() or t
        if re.fullmatch(r"[^\W_]+(?: [^\W_]+){0,2}", o) and not _CJK.search(o) and "\n" not in t and \
                (";" in t or " " not in o):
            # a name translated with several alternatives: "edificio; costruzione", "incantare, affascinare"
            parts = [x for x in re.split(r"\s*;\s*" if ";" in t else r"\s*,\s*", t.rstrip(".")) if x]
            if len(parts) > 1 and all(len(x.split()) <= 3 for x in parts):
                t = parts[0]
        if not _ENDS_SENTENCE.search(o):
            if re.search(r"(?:\.\.\.|\u2026)$", t):  # ellipsis added to a split sentence
                t = re.sub(r"\s*(?:\.\.\.|\u2026)$", "", t) or t
            elif re.search(r"(?<!\.)[.;,]$", t) and not re.search(r"(?:\b\w\.\w\.|\b(?:ecc|etc|ca)\.)$", t, re.I):
                # "scarpe dorate." for "golden boots" (abbreviations like "U.S.A." stay)
                t = t[:-1].rstrip()
        language = dest_lang.split("-")[0]
        if language != "de" and o[:1].isalpha() and o[:1].islower() and t[:1].isupper() \
                and (t[1:2].islower() or (t[1:2] == " " and language != "en")):  # games all in lowercase (Forager)
            t = lower(t[:1], dest_lang) + t[1:]
        if len(t) > 2 and o and o[-1] in _QUOTES and t[-1] == "." and t[-2] in _QUOTES:  # period after the quote
            t = t[:-1]
        t = _same_quote(o, t)
        if original[:1].isspace() or original[-1:].isspace():
            t = original[:len(original) - len(original.lstrip())] + t + original[len(original.rstrip()):]
        return t

    def _translate_one(self, text, origin, dest_lang, context=None, round_=0):
        if len(text) > 1500:
            terms = {k: (context or {}).get(k) for k in ("glossary", "listener", "speaker")}
            pieces = [self._translate_one(p, origin, dest_lang, terms, round_) for p in _split_long(text, 1500)]
            return "" if any(not p for p in pieces) else " ".join(pieces)
        from .text import _TOKEN
        last, echo, echoes_seen = "", None, 0
        same_language = origin.split("-")[0] == dest_lang.split("-")[0]
        current = dict(context or {})
        former = self.key not in TURN_HY  # (TranslateGemma: the only one that gets the hints and the corrections)
        if not former:
            current.update(key=None, references=None)
        key = re.sub(r"[\W_]+", "", current.get("key") or "").casefold()
        references = [r for r in (current.get("references") or {}).values() if r and r.strip()]
        attempts, fix = self._attempts(text, round_), ""
        proposal = None  # (translation, problems) rejected with the fewest problems: for self.rejects
        outside = None  # a good translation, but without a term of the user's glossary: one more attempt
        for n, (temperature, seed) in enumerate(attempts):
            num_predict = min(1024, 64 + 2 * (len(text) // 3 + 1))
            for _ in range(2):
                try:
                    raw, end, _used = self._chat(text, origin, dest_lang, temperature, seed, num_predict, current,
                                                 fix)
                except _SlowLine:
                    self.log('    ! A text is taking the local translator too long: it stays untranslated ("%s")'
                             % text[:50])
                    return ""
                more_room = min(2 * num_predict, self.NUM_CTX - 256)  # truncated: more room, within the context
                if end != "length" or more_room <= num_predict:
                    break
                num_predict = more_room
            translated = self._clean(clean(raw), text, dest_lang)
            problems = translation_problems(text, translated, dest_lang)
            if len(key) >= 6 and key in re.sub(r"[\W_]+", "", translated).casefold() \
                    and key not in re.sub(r"[\W_]+", "", text).casefold():
                problems.append("copied key")  # the model wrote the hint instead of the translation
                current["key"] = None  # the next attempt, without the hint
            if references and not _unchanged(text, translated) and any(_unchanged(r, translated) for r in references):
                problems.append("copied reference")  # an official translation of another language, copied
                current["references"] = {}  # next attempt, without the references (if the same again, it is right)
                references = []
            if not former and self._tasks_hy(current) \
                    and len(_HEADING.findall(translated)) > len(_BRACKET.findall(text)):
                problems.append("copied request")
            fix = ""
            if former and "different numbers" in problems and re.search(r"\d", text):
                fix += NUMBERS_FIX
            if former and "placeholders" in problems:
                fix += PLACEHOLDER_FIX
            if fix and n == 0:
                attempts[1] = attempts[0]  # the same question, with the correction (then the third attempt remains)
            if not problems:
                if same_language or not _unchanged(text, translated):
                    if not glossary.missing(current.get("glossary"), translated):
                        return translated
                    if outside is not None:
                        return outside
                    outside = translated
                    continue
                # equal to the original: we believe it only if it repeats
                echo, echoes_seen = translated, echoes_seen + 1
                if echoes_seen >= 2:
                    return translated  # a text that stayed the same twice is a name or a word that does not change
            elif problems == ["placeholders"] and _TOKEN.search(text):
                last = translated
            if translated.strip() and (proposal is None or len(problems) < len(proposal[1])):
                proposal = (translated, problems)
        if outside is not None:
            return outside
        if self.rejects is not None and proposal is not None:
            self.rejects[text] = proposal
        # with only the placeholders wrong the translation goes back to PatchSmith, which re-translates the pieces
        # between the codes
        return last

    def _for_persons(self, text, plain, origin, dest_lang, context):
        """The translation 'plain' of a sentence with the words that change if who is spoken to, or who speaks, is a
        woman or a man: the sentence is asked again in the two ways (see main_character.questions). In doubt it stays as
        it is."""
        listener, speaker = ((context or {}).get(k) for k in ("listener", "speaker"))
        if not (listener or speaker) or not plain or self.key not in TURN_HY or \
                translation_problems(text, plain, dest_lang):
            return plain
        for who, asked in main_character.questions(text, origin, listener, speaker, bool(context.get("plain"))):
            before = plain
            for *both, called in asked:
                answers = [self._said_as(form % text, origin, dest_lang, context, style) for style, form in both]
                if all(answers):
                    said = (main_character.swap_called if called else main_character.swap)(plain, *answers, who)
                    plain = self._acceptable(text, plain, said, dest_lang, context)
                if plain != before:
                    break
        return plain

    def _said_as(self, text, origin, dest_lang, context, style=None):
        """The answer for a sentence asked in another way; "" if it takes too long."""
        asked, pieces = {"glossary": context.get("glossary"), "style": style}, []
        for piece in _split_long(text, 1500) if len(text) > 1500 else [text]:
            interruption.check()
            try:
                raw, end, _used = self._chat(piece, origin, dest_lang, *self.ATTEMPTS[0], min(1024, 64 + len(piece)),
                                             asked)
            except _SlowLine:
                return ""
            if end == "length":
                return ""
            pieces.append(self._clean(clean(raw), piece, dest_lang))
        return " ".join(pieces)

    def _familiar(self, text, origin, dest_lang, context):
        """The saved translation of a sentence ("plain"), asked again with the words for a friend ("you": see
        familiar.py); the saved one if the answer is not good or does not use them."""
        plain, own = context["plain"], context.get("glossary") or {}
        friend = dict(context, glossary={**own, **context["you"]})
        said = self._acceptable(text, plain, self._said_as(text, origin, dest_lang, friend), dest_lang, context)
        if said == plain or familiar.formal(said, dest_lang, text):
            return plain
        both = self._for_persons(text, said, origin, dest_lang, friend)
        return said if familiar.formal(both, dest_lang, text) else both

    @staticmethod
    def _acceptable(text, plain, said, dest_lang, context):
        """'said' if it is as good as the translation 'plain' for the checks, otherwise 'plain'."""
        terms, width = context.get("glossary"), context.get("width")
        if translation_problems(text, said, dest_lang) or \
                len(glossary.missing(terms, said)) > len(glossary.missing(terms, plain)):
            return plain
        # what was asked of 'plain' and not of the other two: its space, and the letters that the font lacks
        if width and len(said) > max(width, len(plain)) or \
                any(c in (context.get("do_not_use") or "") and not c.isspace() and c not in plain for c in said):
            return plain
        return said

    def translate_lines(self, lines, origin, dest_lang, contexts=None, rounds=None):
        """Translates the lines, 'parallel' at a time (the graphics card processes several together); the order stays
        that of the lines. With 'Stop' or an error, those already translated are in e.partials. rounds: for each line
        how many times it has already been tried (0 or missing: first round, see _attempts)."""
        self._ensure_server()
        if progress.current():  # for the window's bar: the model is loaded, these lines start
            progress.current().lines(lines)
        contexts = list(contexts or [])
        rounds = list(rounds or [])
        output = [None] * len(lines)
        start = time.monotonic()

        def one(i):
            interruption.check()
            context = contexts[i] if i < len(contexts) else None
            if (context or {}).get("you"):
                return self._familiar(lines[i], origin, dest_lang, context)
            translated = (context or {}).get("plain")  # the saved translation, if only the words for them can change
            if not translated or self.key not in TURN_HY or translation_problems(lines[i], translated, dest_lang) or \
                    glossary.missing(context.get("glossary"), translated):
                translated = self._translate_one(lines[i], origin, dest_lang, context,
                                                 rounds[i] if i < len(rounds) else 0)
            return self._for_persons(lines[i], translated, origin, dest_lang, context)
        try:
            if self.parallel <= 1 or len(lines) <= 1:
                for i in range(len(lines)):
                    output[i] = one(i)
                    self._line_done(lines[i])
            else:
                pool = concurrent.futures.ThreadPoolExecutor(self.parallel)
                futures = {pool.submit(one, i): i for i in range(len(lines))}
                try:
                    for f in concurrent.futures.as_completed(futures):
                        output[futures[f]] = f.result()
                        self._line_done(lines[futures[f]])
                except BaseException:
                    pool.shutdown(wait=True, cancel_futures=True)  # the requests already sent finish
                    for f, i in futures.items():
                        if output[i] is None and f.done() and not f.cancelled() and f.exception() is None:
                            output[i] = f.result()
                    raise
                pool.shutdown()
        except BaseException as e:  # "Stop" or error halfway: the lines already translated are not lost
            e.partials = [u if u is not None else "" for u in output]
            raise
        finally:
            self.lines_elapsed += time.monotonic() - start
        return output

    def _line_done(self, line):
        from . import ollama
        self.lines_done += 1
        self.units_done += ollama.units(len(line))
        if progress.current():
            progress.current().line(line)
        if self.lines_done == 20 and self.seconds > 0 and not self._warned_slow:
            per_second = self.token / self.seconds
            self._warned_slow = True
            self.log(DETAIL + "    Local translator: %.0f tokens per second%s" % (
                per_second, ", %d lines together" % self.parallel if self.parallel > 1 else ""))
            if per_second < 6:
                self.log("    ! It's slow: if the game is open, close it; otherwise try the Fast model."
                         if self.key not in ollama.FAST else
                         "    ! It's slow: if the game is open, close it. The translations are saved as they are done: "
                         "you can press Stop at any time and resume later.")

    def remember_pace(self):
        """At the end of a translation: its pace, for the times said before the next ones."""
        from . import ollama
        if self.lines_done >= 50:
            ollama.remember_pace(self.key, self.lines_elapsed / self.units_done)

    def close(self):
        """Frees the graphics card and closes the server (if this translator started it)."""
        if self._server is not None and self._ready:
            try:
                self._server.call("/api/generate", {"model": self.model, "keep_alive": 0}, timeout=30)
            except (OSError, ValueError):
                pass
        if self._server is not None and self._owned:
            self._server.close()
            self._server = None
        self._ready = False


def _ai_service(*args, **kw):
    from .ai_service import AIService  # (it uses this module)
    return AIService(*args, **kw)


BACKEND = {"local": Local, "google": GoogleFree, "deepl": DeepL, "mymemory": MyMemory, "ai": _ai_service,
           "fake": Fake}
DESCRIPTIONS = {
    "local": "Local translator (on your PC: no limits, no blocks)",
    "google": "Free Google (unofficial, often blocked: Google may reject it)",
    "deepl": "DeepL (free with your key, 500,000 characters per month)",
    "mymemory": "MyMemory (without an account, 50,000 characters per day with your email)",
    "ai": "AI service with your key (OpenAI, Claude, Gemini...: it charges your account)",
}


def credentials():
    """DeepL key and email for MyMemory: from the environment variables or from settings.json."""
    from . import project
    data = {}
    try:
        with open(project.data_folder("settings.json"), encoding="utf-8") as f:
            data = legacy.load(f)
    except (OSError, ValueError):
        pass
    return {"deepl_key": data.get("deepl_key") or os.environ.get("PATCHSMITH_DEEPL") or "",
            "email_mymemory": data.get("email_mymemory") or os.environ.get("PATCHSMITH_EMAIL") or "",
            "deepl_from_env": not data.get("deepl_key") and bool(os.environ.get("PATCHSMITH_DEEPL")),
            "local_model": data.get("local_model") or os.environ.get("PATCHSMITH_MODEL")
            or os.environ.get("PATCHSMITH_MODELLO") or ""}


def default():
    """The proposed translator: always the local one (no limits, no blocks), even if it is not installed yet.
    On a new PC the first step is to install it ("to install" and the "Install..." button next to it): free Google
    often rejects PatchSmith's requests from the very first one."""
    return "local"


def probe_local(model=None, log=print, text="Start game", a="it", server=None):
    """Test of the local translator (after installation): starts the server, loads the model and translates a
    sentence, measuring the times. {'ok', 'translation', 'startup' (seconds to start the server and load the model),
    'seconds' (for the sentence), 'gpu' (how much of the model is on the graphics card, from 0 to 1; None if
    unknown), 'message' (for the player)}. Does not raise translator errors: if the test fails, the message says so.
    server: for the tests."""
    from . import ollama
    key = model if model in ollama.MODELS and (server is not None or ollama.model_present(model)) \
        else ollama.default_model()
    a = "it" if (a or "en").split("-")[0].lower() == "en" else a  # (in English the sentence would stay the same)
    translator = Local(key, log=log, server=server)
    output = {"ok": False, "translation": None, "startup": None, "seconds": None, "gpu": None, "model": key}
    start = time.monotonic()
    try:
        translator._ensure_server()
        output["startup"] = time.monotonic() - start
        try:
            loaded = translator._server.call("/api/ps").get("models", [])
        except (OSError, ValueError, AttributeError):
            loaded = []
        for m in loaded:
            if m.get("name") == translator.model and m.get("size"):
                output["gpu"] = max(0.0, min(1.0, m.get("size_vram", 0) / m["size"]))
        before = time.monotonic()
        response = translator.translate_lines([text], "en", a)[0]
        output["seconds"] = time.monotonic() - before
    except Exception as e:  # noqa: BLE001 - the installation succeeded: here we only say how the test went
        output["message"] = "the translation test failed: %s" % (
            e if isinstance(e, BackendError) else "%s: %s" % (type(e).__name__, e))
        return output
    finally:
        translator.close()
    output["translation"] = response
    if not response or _unchanged(response, text):
        output["message"] = ('the translation test failed: "%s" stayed untranslated. Try again; if it happens again, '
                               "create a report." % text)
        return output
    output["ok"] = True
    sheet = output["gpu"]
    where = ("" if sheet is None else ", on the graphics card" if sheet > 0.95 else
            ", partly on the graphics card (a bit slower)" if sheet > 0 else
            ", but only with the processor, without a graphics card: it will be slow (update the graphics card driver, "
            'or choose the "Fast" model)')
    output["message"] = "ready%s: \"%s\" -> \"%s\" in %s (startup and model loading: %s)." % (
        where, text, response, _seconds(output["seconds"]), _seconds(output["startup"]))
    return output


def _seconds(value_):
    return "%.1f s" % value_ if value_ < 10 else "%d s" % round(value_)


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def verify_translator(name, credential, opener=None):
    """(ok, message) for the "Check" button: does the DeepL key or the MyMemory email really work? For the AI services
    'credential' has service, address, key, model and language (see ai_service.choice)."""
    try:
        if name == "ai":
            from . import ai_service
            return ai_service.check_service(credential, credential.get("language") or "it", opener=opener)
        if name == "deepl":
            used, limit = DeepL(credential, log=lambda _m: None, opener=opener).verify()
            if limit:
                return True, ("The DeepL key works. This month you've used %s of %s characters (%s left)."
                              % tuple(format(n, ",d") for n in (used, limit, max(0, limit - used))))
            return True, "The DeepL key is working."
        if name == "mymemory":
            email = (credential or "").strip()
            if email and not EMAIL.match(email):
                return False, "\"%s\" doesn't seem to be a valid email address: please check that it's written " \
                    "correctly (e.g., name@example.it)." % email
            MyMemory(email or None, log=lambda _m: None, opener=opener).verify()
            if email:
                return True, ("MyMemory responds and accepts the email: you can translate up to 50,000 characters per "
                              "day. MyMemory doesn't use accounts and doesn't send confirmations: the email only "
                              "raises the limit (without it: 5,000 characters per day).")
            return True, ("MyMemory responds: Without email, you can translate 5,000 characters per day. With your "
                          "email, you can translate up to 50,000 (no account required).")
    except BackendError as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001 - no network or odd answer: explain it, no exceptions in the window
        return False, ("I'm unable to reach the service (%s). Please check your connection and try again."
                       % type(e).__name__)
    return False, "This translator has nothing to verify."


def create_backend(name, log=print):
    if name == "none":
        return NoTranslator()
    if name not in BACKEND:
        raise ValueError("Unknown backend: %s (available: %s)" % (name, ", ".join(BACKEND)))
    if name == "google":
        return GoogleFree(log=log)
    if name == "deepl":
        c = credentials()
        d = DeepL(c["deepl_key"], log=log)
        d.from_variable = c["deepl_from_env"]
        return d
    if name == "mymemory":
        return MyMemory(credentials()["email_mymemory"], log=log)
    if name == "ai":
        from . import ai_service
        return ai_service.create(log)
    if name == "local":
        from . import ollama
        if ollama.state() != "ready":  # right away: before installing or changing anything in the game
            raise BackendError(NOT_INSTALLED, "TRANSLATOR_MISSING", command=INSTALL_COMMAND)
        model = ollama.in_use(credentials()["local_model"])
        if model not in ollama.MODELS or not ollama.model_present(model):
            if model in ollama.MODELS:
                log("  The %s model is not downloaded: using %s." % (ollama.MODELS[model]["label"],
                                                                  ollama.MODELS[ollama.default_model()]["label"]))
            model = ollama.default_model()
        return Local(model, log=log)
    return Fake()
