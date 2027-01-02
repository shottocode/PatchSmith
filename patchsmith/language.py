"""Languages: readable names, the Windows language and automatic detection of the game's language.

Detection works without the network:
- first it looks at the script (kana -> Japanese, hangul -> Korean, ideograms -> Chinese, Cyrillic...);
- for languages with the Latin alphabet it counts the most frequent words (articles, prepositions...).
"""
import collections
import locale
import re
import sys

AUTO = "auto"

# Codes of the languages with their English name: those of Google Translate, plus the two regional ones (REGIONAL),
# which each translator receives with the code it knows (see backend).
NAMES = {
    "en": "English", "it": "Italian", "ja": "Japanese", "zh-CN": "Simplified Chinese",
    "zh-TW": "Traditional Chinese", "ko": "Korean", "fr": "French", "de": "German", "es": "Spanish",
    "pt": "Portuguese", "ru": "Russian", "pl": "Polish", "tr": "Turkish", "nl": "Dutch", "sv": "Swedish",
    "da": "Danish", "no": "Norwegian", "fi": "Finnish", "cs": "Czech", "hu": "Hungarian", "ro": "Romanian",
    "el": "Greek", "uk": "Ukrainian", "ar": "Arabic", "he": "Hebrew", "th": "Thai", "vi": "Vietnamese",
    "id": "Indonesian", "hi": "Hindi", "pt-BR": "Brazilian Portuguese", "es-419": "Latin American Spanish",
}
# Regional languages: only to translate into (the "To" menu). The game's language is recognized without its region.
REGIONAL = ("pt-BR", "es-419")
AUTO_LABEL = "Detect automatically"

# Language names written in their own language: in language selection menus they must not be translated.
ENDONYMS = {
    "English", "Español", "Español (Latinoamérica)", "Español - Latinoamérica", "Français", "Deutsch", "Italiano",
    "Português", "Português - Brasil", "Português (Brasil)", "Português Brasileiro", "Русский", "Українська",
    "Polski", "Türkçe", "Nederlands", "Svenska", "Dansk", "Norsk", "Suomi", "Čeština", "Magyar", "Română",
    "Ελληνικά", "日本語", "한국어", "简体中文", "繁體中文", "中文", "中文(简体)", "中文(繁體)", "ภาษาไทย",
    "Tiếng Việt", "Bahasa Indonesia", "العربية", "עברית", "हिन्दी",
}


# Name of each language in the language itself (for the language menu entry that now shows the translation).
ENDONYM = {
    "en": "English", "it": "Italiano", "fr": "Français", "de": "Deutsch", "es": "Español", "pt": "Português",
    "ru": "Русский", "pl": "Polski", "ja": "日本語", "ko": "한국어", "zh-CN": "简体中文", "zh-TW": "繁體中文",
    "nl": "Nederlands", "tr": "Türkçe", "sv": "Svenska", "da": "Dansk", "no": "Norsk", "fi": "Suomi",
    "cs": "Čeština", "hu": "Magyar", "ro": "Română", "el": "Ελληνικά", "uk": "Українська",
    "pt-BR": "Português (Brasil)", "es-419": "Español (Latinoamérica)",
}

# regions where the Spanish of Latin America is used (419 = Latin America; UR: Uruguay in Python's Windows list)
_LATIN_AMERICA = set("419 latam ar bo br bz cl co cr cu do ec gt hn mx ni pa pe pr py sv us ur uy ve".split())

# the same language under another code: Norwegian (Bokmål), the former codes of Hebrew and Indonesian, Filipino
_SAME_CODES = {"nb": "no", "iw": "he", "in": "id", "tl": "fil"}


def comparison_key(code):
    """Key to compare two languages: the base language ('pt-BR' -> 'pt'), but Chinese by script
    ('zh-TW', 'zh-HK', 'zh-Hant' -> 'zh-hant'; 'zh-CN', 'zh-SG', 'zh-Hans', 'zh' -> 'zh-hans'):
    traditional and simplified are different written languages and are not interchangeable."""
    c = (code or "").strip().replace("_", "-").lower()
    base = c.split("-")[0]
    if base in ("zh", "chinese", "schinese", "tchinese"):
        if c == "tchinese" or any(p in ("tw", "hk", "mo", "hant") for p in c.split("-")[1:]):
            return "zh-hant"
        return "zh-hans"
    return _SAME_CODES.get(base, base)


def same_language(a, b):
    """True also for two varieties of the same language ('pt' and 'pt-BR'): see same_variety."""
    return comparison_key(a) == comparison_key(b)


def variety(code):
    """The variety of a language: 'pt-BR' for the Portuguese of Brazil, 'es-419' for the Spanish of Latin America
    ('es-MX', 'es-AR'...), 'pt' and 'es' for the others (also without a region: it is not known which one it is), the
    comparison key for the other languages."""
    key = comparison_key(code)
    regions = (code or "").strip().replace("_", "-").lower().split("-")[1:]
    if key == "pt" and "br" in regions:
        return "pt-BR"
    if key == "es" and _LATIN_AMERICA.intersection(regions):
        return "es-419"
    return key


def same_variety(a, b):
    """True if a translation into 'a' is also one into 'b': the same language and, for Portuguese and Spanish, the same
    side of the ocean."""
    return variety(a) == variety(b)


def best(candidates, dest_lang):
    """The code among 'candidates' that best matches 'dest_lang': the same code, then the same variety of Portuguese or
    Spanish ('es-MX' for 'es-419', 'pt-PT' for 'pt'), then the language without a region ('it', 'zh-Hans'), then another
    variant of the same language (never the other Chinese script). None if none matches."""
    dest = (dest_lang or "").strip().replace("_", "-").lower()
    key = comparison_key(dest)
    votes = []
    for c in candidates:
        n = (c or "").strip().replace("_", "-").lower()
        if not n or comparison_key(n) != key:
            continue
        rank = 0 if n == dest else 1 if key in ("pt", "es") and same_variety(n, dest) else \
            2 if n in (key, dest.split("-")[0]) else 3
        votes.append((rank, n, c))
    return min(votes)[2] if votes else None


def upper(text, code):
    """A text in capitals: in Turkish and Azerbaijani the capital of 'i' is 'İ', and 'I' that of 'ı'."""
    return (text.replace("i", "İ") if comparison_key(code) in ("tr", "az") else text).upper()


def lower(text, code):
    return (text.replace("I", "ı").replace("İ", "i") if comparison_key(code) in ("tr", "az") else text).lower()


def endonym(code):
    return ENDONYM.get(code) or ENDONYM.get((code or "").split("-")[0])


def label(code):
    """'Italian (it)'; 'Detect automatically' for auto; the code itself if unknown."""
    if code == AUTO:
        return AUTO_LABEL
    return "%s (%s)" % (NAMES[code], code) if code in NAMES else code


def known_label(code):
    """The label of a code written by a game ('fr-FR' -> 'French (fr)', 'pt-br' -> 'Brazilian Portuguese (pt-BR)',
    'es-MX' -> 'Latin American Spanish (es-419)'); the code itself if it is no known language."""
    known = next((c for c in NAMES if c.lower() == (code or "").strip().replace("_", "-").lower()), None)
    return label(known or best(NAMES, code) or code) if code else ""


def already_label(src_lang, dest_lang):
    """The language to name in "The game is already in ...": the chosen one, or the game's if it is another variety of
    it (a game in the Spanish of Spain for who chose the one of Latin America)."""
    return label(dest_lang if src_lang in (None, AUTO) or same_variety(src_lang, dest_lang) else src_lang)


def labels(with_auto=False):
    """The labels of the menus: with_auto=True for "From" ("Detect automatically" first, without the regional
    languages), False for "To" (each regional language right after its own)."""
    main_languages = ["en", "it", "ja", "zh-CN", "ko", "fr", "de", "es", "es-419", "pt", "pt-BR", "ru"]
    other_ones = sorted((c for c in NAMES if c not in main_languages), key=lambda c: NAMES[c])
    return ([AUTO_LABEL] if with_auto else []) + [label(c) for c in main_languages + other_ones
                                                  if not (with_auto and c in REGIONAL)]


def _italian():
    """The Italian interface texts (names typed or saved in Italian are still understood)."""
    from .ui_language import texts_of
    return texts_of("it")


def code(text):
    """From a label ('Italian (it)'), name ('italian', also the Italian 'italiano') or code ('it') to the code."""
    t = (text or "").strip()
    italian = _italian()
    if not t or t.lower() in (AUTO_LABEL.lower(), italian.get(AUTO_LABEL, AUTO_LABEL).lower(), AUTO):
        return AUTO
    m = re.search(r"\(([A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,4})?)\)\s*$", t)
    if m:
        return next((c for c in NAMES if c.lower() == m.group(1).lower()), m.group(1))
    for c, name in NAMES.items():
        if t.lower().replace("_", "-") in (name.lower(), c.lower(), italian.get(name, name).lower()):
            return c
    return t


def _windows_locale(number):
    """'pt_BR' from a Windows language number (LCID), or None. The Spanish ones missing from Python's list (Latin
    America, Cuba...) are all from Latin America: only Spain has two, both in the list."""
    name = locale.windows_locale.get(number)
    return name or ("es_419" if number & 0x3FF == 0x0A and number >> 10 else None)


def windows_language(default_language="it"):
    """Code of the Windows interface language (or of the system), e.g. 'it'; 'pt-BR' for a Windows in Brazilian
    Portuguese, 'es-419' for one in a Spanish of Latin America (Mexico, Argentina...)."""
    name = None
    if sys.platform.startswith("win"):
        try:
            import ctypes
            name = _windows_locale(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        except (AttributeError, OSError):
            name = None
    if not name:
        name = (locale.getlocale()[0] or "")
    name = name.replace("-", "_")
    if name.lower().startswith("zh"):
        return "zh-TW" if name.upper().endswith(("TW", "HK", "MO")) else "zh-CN"
    primary = name.split("_")[0].lower()
    if primary == "nb" or primary == "nn":
        primary = "no"
    if primary not in NAMES:
        return default_language
    return variety(name) if variety(name) in REGIONAL else primary


_DAY_WORDS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_MONTH_WORDS = "January February March April May June July August September October November December".split()


def calendar_names(code):
    """{English name: name in the language} of days and months, long and short ("Monday", "Mon"), as Windows writes
    them: alone, "Sun" and "March" are also other words for a translator. Empty if Windows does not know the
    language."""
    try:
        import ctypes
        read = ctypes.WinDLL("kernel32").GetLocaleInfoEx
        read.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_int]
    except (ImportError, AttributeError, OSError):
        return {}

    def name(number):
        buffer = ctypes.create_unicode_buffer(90)
        return buffer.value.strip() if read(code, number, buffer, 90) else ""

    output, short = {}, {}
    # LOCALE_SDAYNAME1, LOCALE_SABBREVDAYNAME1; LOCALE_SMONTHNAME1, LOCALE_SABBREVMONTHNAME1
    for names, first, first_short in ((_DAY_WORDS, 0x2A, 0x31), (_MONTH_WORDS, 0x38, 0x44)):
        for i, english in enumerate(names):
            output[english], short[english[:3]] = name(first + i), name(first_short + i)
            if not any(c.isalpha() for c in short[english[:3]]):  # Japanese and Korean: only the number of the month
                short[english[:3]] = output[english]
    if not all(output.values()) or all(k == v for k, v in output.items()):
        return {}  # (for a language it does not know, Windows answers in English)
    return dict(short, **output)  # ("May" is both: the long one)


_SWITCH_WORDS = {  # "on" and "off" of an option
    "it": "sì no", "es": "sí no", "fr": "oui non", "de": "an aus", "pt": "sim não", "nl": "aan uit",
    "pl": "wł. wył.", "sv": "på av", "no": "på av", "da": "til fra", "fi": "päällä pois",
    "cs": "zap. vyp.", "hu": "be ki", "tr": "açık kapalı", "vi": "bật tắt",
    "ru": "вкл. выкл.", "uk": "увімк. вимк.",
    "ja": "オン オフ", "ko": "켬 끔", "zh-CN": "开 关", "zh-TW": "開 關"}


def switches(texts, orig, dest):
    """{text: translation} of the "On" and "Off" of the options, if a game in English has both: alone, a translator
    takes "on" for "on the table". Empty for a language that is not in the list."""
    pair = (_SWITCH_WORDS.get(dest) or _SWITCH_WORDS.get(dest.split("-")[0]) or "").split()
    found = [(t, t.strip().lower()) for t in texts if t.strip().lower() in ("on", "off")]
    if orig.split("-")[0] != "en" or not pair or len({word for _, word in found}) < 2:
        return {}
    output = {}
    for text, word in found:
        new, old = pair[word == "off"], text.strip()
        new = new.upper() if old.isupper() else new[0].upper() + new[1:] if old[0].isupper() else new
        output[text] = text.replace(old, new)
    return output


def in_menu(texts, orig, dest):
    """{"English": "Italiano"}: the game's language menu, where the entry of the original language now shows the
    translation, in the games where this takes the place of the original texts. Only if the texts also have the name of
    another language in the language itself (日本語, Français), as such a menu does: alone, or next to "French", it may
    be a school subject."""
    old, new = endonym(orig), endonym(dest)
    names = {t.strip() for t in texts if t.strip() in ENDONYMS}
    return {t: t.replace(old, new) for t in texts if t.strip() == old} if old in names and new and len(names) > 1 \
        else {}


# --- detection ----------------------------------------------------------------------------------

_WRITING_SYSTEMS = [  # (language, character ranges)
    ("ko", [(0xAC00, 0xD7AF), (0x1100, 0x11FF), (0x3130, 0x318F)]),
    ("kana", [(0x3040, 0x30FF), (0x31F0, 0x31FF)]),
    ("han", [(0x4E00, 0x9FFF), (0x3400, 0x4DBF)]),
    ("cyrillic", [(0x0400, 0x04FF)]),
    ("el", [(0x0370, 0x03FF)]),
    ("ar", [(0x0600, 0x06FF)]),
    ("he", [(0x0590, 0x05FF)]),
    ("th", [(0x0E00, 0x0E7F)]),
    ("hi", [(0x0900, 0x097F)]),
]

_WORDS = {
    "en": "the and of to a in is you that it for on with as are this be your or not can will have from at by "
          "all an if no was what into out up",
    "it": "il di che e la per un una non è in del della le si con sono al alla gli lo da ma come più questo "
          "tuo tua nel nella dei delle anche",
    "fr": "le la les de des et un une est vous pas pour que en du dans sur avec ce qui votre au plus il elle "
          "sont ne",
    "de": "der die das und ist nicht ein eine zu den mit sie es du ich von auf für dem sich auch wird im "
          "werden",
    "es": "el la los las de y que en un una es no para con por se del al lo tu su más está como pero",
    "pt": "o a os as de e que em um uma é não para com do da por se no na você seu sua mais como",
    "nl": "de het een en van is niet dat je op te met voor zijn ook dit naar",
    "pl": "i w na nie z się to jest że do o jak ale co czy jego tak po",
    "tr": "ve bir bu da de için ile ne çok değil gibi olarak daha mi",
    "sv": "och att det som en är på för med inte har till av den om",
}
_WORDS = {k: set(v.split()) for k, v in _WORDS.items()}
# the other languages with the Latin alphabet: only to recognize the language of the game (detect), where they win if
# their words are clearly more than those of the languages above
_OTHER_WORDS = {
    "id": "yang dan di ke dari ini itu aku kamu tidak untuk dengan akan ada saya kita kau bisa adalah apa sudah juga "
          "pada",
    "vi": "và là của không có cho được một này với các những bạn tôi người để trong đã",
    "da": "og at det er en på ikke til med jeg du den af har som der hvad mig dig",
    "no": "og å det er en på ikke til med jeg du den av har som hva meg deg",
    "fi": "ja on ei se että hän mutta niin kuin olen sinä minä tämä mitä ovat oli joka kun",
    "cs": "a je se na to že v s ne jsem ale jak tak pro jsi by co ten jsou není",
    "hu": "a az és hogy nem egy ez de van is meg csak el ha mit vagy",
    "ro": "și în nu este să cu pe la de un o ce din mai sunt pentru care",
}
_OTHER_WORDS = {k: set(v.split()) for k, v in _OTHER_WORDS.items()}
# frequent words of a language that in the _WORDS lists appear only among those of other languages: in an Italian
# text "se", "tu", "su", "no" do not mean that it is Spanish
ALSO_IN = {"it": {"a", "o", "i", "no", "se", "su", "tu", "ne", "te", "mi", "ce", "sua", "do", "po", "ve", "qui"},
           # ("Je te dis", "Tu es": 177 official sentences of 12,683 were taken for another language, now 8)
           "fr": {"as", "es", "je", "ma", "mais", "non", "on", "te", "tu", "y"},
           "tr": {"a", "an", "e", "en", "i", "in", "o", "on", "un"}}


def obvious_language(text, wait):
    """The language (a _WORDS code) whose frequent words the text clearly has instead of those of the expected
    language 'wait': at least 2, and more than those of 'wait'. None if no other language shows (also for short texts
    without frequent words: doubt is not enough). A word that also belongs to the expected language ("la", "in", "se")
    counts only for it."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    target_files = wait.split("-")[0]
    own_letters = _WORDS.get(target_files, set()) | ALSO_IN.get(target_files, set())
    periods = {code: sum(1 for p in words if p in item_set and (code == target_files or p not in own_letters))
             for code, item_set in _WORDS.items()}
    best = max(periods, key=periods.get)
    if best != target_files and periods[best] >= 2 and periods[best] > periods.get(target_files, 0):
        return best
    return None


# more frequent words, for a single sentence (of_sentence): also those that several languages have
_SENTENCE_WORDS = {
    "en": "do we he she they my me his her their our but when there which who has have had been get now just only them "
          "then than some more here where how why i'm don't it's i your yours does did should would could so am were",
    "it": "mi ti ci vi ho hai ha abbiamo sei sono era se no a i o questa quella quello qui io lui lei noi suo sua mio "
          "mia ma dove quando chi tutto tutti dal dalla ed ne perché cosa solo ancora molto bene fare",
    "es": "me te he ha has hay a o si sí ya mi mis tus sus le les muy este esta esto eso ese esa todo todos yo él ella "
          "qué cuando donde sin soy eres son ser fue tiene vamos aquí ahora bien solo nada hacer porque nos",
    "pt": "me te eu ele ela isso isto esse essa este esta foi ser tem ter muito já só mas ou seus suas meu minha nos "
          "está são aqui agora tudo quando onde sem vou vai bem ao à pode porque sobre até quem",
    "fr": "je tu nous mon ma mes ton ta tes son sa ses on y a ai as c'est j'ai suis es cette ces mais ou où si tout "
          "tous bien plus aux par comme quand leur être fait faire très lui moi toi ça n'est qu'il",
    "de": "wir ihr mein meine dein deine sein seine hat habe haben war wenn aber noch nur so wie was wer hier mir mich "
          "dir dich uns euch im am an aus bei nach vom zum zur dass kann kein keine oder schon alle"}
_LANGUAGES_OF = {}  # word -> the languages it is frequent in
for _code, _set in [*_WORDS.items(), *_OTHER_WORDS.items(), *((k, v.split()) for k, v in _SENTENCE_WORDS.items())]:
    for _word in _set:
        _LANGUAGES_OF.setdefault(_word, set()).add(_code)
_MARKUP = re.compile(r"<[^<>]*>|\{[^{}]*\}|\[[^\[\]]*\]|%\w|\\[nrt]")
# whole words: not the letters of a code ("c05a7ada") or of an internal name ("Level_to_the_left")
_WHOLE_WORD = re.compile(r"(?<![\w'-])[^\W\d_]+(?:['-][^\W\d_]+)*(?!\w)")
_LETTER = re.compile(r"[^\W\d_]")
_NOT_ENGLISH = re.compile("[¿¡àáâãäçèéêëìíîïñòóôõöùúûüßœąćęłńśźżăâîșțřšžůőűğışåæø]")
_NOT_LATIN = {name: re.compile("[%s]" % "".join("%c-%c" % r for r in ranges)) for name, ranges in _WRITING_SYSTEMS}
_ANY_NOT_LATIN = re.compile("|".join(r.pattern for r in _NOT_LATIN.values()))
# (characters that Japanese does not use: its names have often no kana)
_SIMPLIFIED = re.compile("[们这说对时为问题开关还过发现经样让给从战击级启动伤敌选择获进设见长门头东车马书买无]")
_TRADITIONAL = re.compile("[們這說對會來國關沒發經樣點讓從戰擊啟擇將與裡麼嗎]")
_OWN_LETTERS = (("zh", re.compile("%s|%s" % (_SIMPLIFIED.pattern, _TRADITIONAL.pattern))), ("ja", _NOT_LATIN["kana"]),
                ("ru", re.compile("[ыэёъ]")), ("uk", re.compile("[іїєґ]")))


def own_letters(text):
    """The languages that the letters of a text belong to, among those that share ideograms or Cyrillic: ["zh"] for
    "设置", ["uk"] for "Їжа", none for "設定" (also Japanese) and "Меч" (also Ukrainian), two for a text in a language
    that has the letters of both (Belarusian, Kazakh)."""
    low = text.lower()
    return [code for code, letters in _OWN_LETTERS if letters.search(low)]


def of_sentence(text):
    """The language of a single sentence, None if it can't be told: too short, a name, technical, or with as many
    frequent words of one language as of another."""
    if text.isascii() and text.count(" ") < 2:
        return None
    text = _MARKUP.sub(" ", text)
    if _ANY_NOT_LATIN.search(text):
        letters = len(_LETTER.findall(text))
        counts = {name: len(pattern.findall(text)) for name, pattern in _NOT_LATIN.items()}
        most = max(counts, key=counts.get)
        if letters >= 6 and counts["kana"] and counts["kana"] + counts["han"] > 0.5 * letters:
            return "ja"
        if letters >= 6 and counts[most] > 0.5 * letters:
            if most not in ("han", "cyrillic"):
                return most if most != "kana" else "ja"
            names, low = ("zh-CN", "zh-TW") if most == "han" else ("ru", "uk"), text.lower()
            first, second = (len(_SIMPLIFIED.findall(text)), len(_TRADITIONAL.findall(text))) if most == "han" else \
                (sum(c in "ыэё" for c in low), sum(c in "іїєґ" for c in low))
            return names[first < second] if first != second else None
        if letters < 6 or sum(counts.values()) > 0.5 * letters:
            return None
    text = text.lower().replace("’", "'")
    words = set(_WHOLE_WORD.findall(text))
    if len(words) < 3:
        return None
    votes = {}
    for w in words:
        for code in _LANGUAGES_OF.get(w, ()):
            votes[code] = votes.get(code, 0) + 1
    if _NOT_ENGLISH.search(text):  # (a "café" in an English sentence: it stays in doubt)
        votes.pop("en", None)
    most = max(votes.values(), default=0)
    best = [code for code, n in votes.items() if n == most]
    return best[0] if most >= 2 and len(best) == 1 else None


# --- a game translated only in part -------------------------------------------------------------

_ALPHABETS = {"ja": {"kana", "han"}, "zh": {"han"}, "ru": {"cyrillic"}, "uk": {"cyrillic"}}
_SENTENCE_END = re.compile("[.!?\u2026\u3002\uff01\uff1f\u061f\u0964][\"'\u201d\u2019\u00bb)\u300d\u300f\uff09]*\\s*$")


def _alphabet(code):
    """The writing systems of a language."""
    base = code.split("-")[0]
    return _ALPHABETS.get(base) or {base if base in _NOT_LATIN else "latin"}


def _written_in(text, alphabet):
    """True if more than half of a text is in these writing systems (not the Latin one). An ideogram or a kana counts
    for two and a half letters, as in backend._weight: a sentence has that many fewer."""
    if text.isascii() or text.strip() in ENDONYMS:
        return False
    text = _MARKUP.sub(" ", text)
    theirs = rest = 0
    for name, pattern in _NOT_LATIN.items():
        n = len(pattern.findall(text)) * (2.5 if name in ("kana", "han", "ko") else 1)
        theirs, rest = (theirs + n, rest) if name in alphabet else (theirs, rest + n)
    return theirs > rest + len(_LETTER.findall(_ANY_NOT_LATIN.sub("", text)))


def only_sentences(code, dest):
    """True if what is still in 'code' can't be told from its alphabet: only for whole sentences it is sure."""
    return "latin" in _alphabet(code) or bool(_alphabet(code) & _alphabet(dest))


def still_in(text, code, dest):
    """True if a text of a game in the language 'dest' is surely still in 'code' (see left_in)."""
    if only_sentences(code, dest):
        return same_language(of_sentence(text), code)
    return _written_in(text, _alphabet(code))


def left_in(texts, found, dest):
    """The language of the texts still to translate in a game that someone has translated only in part into 'dest', None
    if it is not such a game. found: the language of the whole game (see detect). A few texts are no part of a game:
    the credits, a song, the names of the languages. Nor are they if they are in several languages: the game has them
    all."""
    texts = list(dict.fromkeys(texts))
    total, sure = len(texts), collections.Counter(filter(None, map(of_sentence, texts)))
    least = max(5, min(20, 0.2 * total), 0.03 * total)
    done = sum(n for code, n in sure.items() if code.split("-")[0] == dest.split("-")[0])
    ours = _alphabet(dest)
    if found.split("-")[0] != dest.split("-")[0]:  # most of it is still to translate
        return found if ours == {"latin"} != _alphabet(found) and done >= least else None
    others = sum(sure.values()) - done
    foreign = [t for t in texts if _written_in(t, _NOT_LATIN.keys() - ours)]
    if len(foreign) >= least:
        code = detect(foreign)[0]
        rest = [t for t in foreign if still_in(t, code, dest)]
        if len(rest) >= least and sure[code] >= 0.7 * others and (
                len(rest) >= 0.2 * total or sum(bool(_SENTENCE_END.search(t)) for t in rest) >= 0.2 * len(rest)):
            return code
    code, n = max(((c, n) for c, n in sure.items() if c.split("-")[0] != dest.split("-")[0]), key=lambda x: x[1],
                  default=(None, 0))
    # (a real game in English has a fifth of its sentences in French)
    return code if n >= max(20, 0.3 * (done + others)) and n >= 0.7 * others else None


def _writing_system(c):
    o = ord(c)
    for name, ranges in _WRITING_SYSTEMS:
        for a, b in ranges:
            if a <= o <= b:
                return name
    return "latin" if c.isalpha() else None


def detect(texts, maximum=200_000):
    """(code, description) of the prevailing language in the texts. ('en', ...) if it cannot be told."""
    sample = "\n".join(texts)
    if len(sample) > maximum:  # from the whole game: a translation left halfway has only its start
        piece, step = maximum // 20, (len(sample) - maximum // 20) // 19
        sample = "\n".join(sample[i * step:i * step + piece] for i in range(20))
    counts = {}
    for c in sample:
        s = _writing_system(c)
        if s:
            counts[s] = counts.get(s, 0) + 1
    letters = sum(counts.values())
    if not letters:
        return "en", "no text: I will use English"

    kana, han = counts.get("kana", 0), counts.get("han", 0)
    if (kana + han) / letters > 0.3:
        if kana > 0.05 * (kana + han):
            return "ja", "Japanese characters (kana)"
        return "zh-CN", "Chinese ideograms"
    for language in ("ko", "el", "ar", "he", "th", "hi"):
        if counts.get(language, 0) / letters > 0.3:
            return language, "alphabet"
    if counts.get("cyrillic", 0) / letters > 0.3:
        ukrainian = sum(sample.count(c) for c in "ієїґІЄЇҐ")
        return ("uk" if ukrainian > 0.005 * counts["cyrillic"] else "ru"), "Cyrillic alphabet"

    words = re.findall(r"[^\W\d_]+", sample.lower())
    if not words:
        return "en", "unrecognized text: I will use English"
    scores = {language: sum(1 for p in words if p in item_set) for language, item_set in _WORDS.items()}
    best = max(scores, key=scores.get)
    others = {language: sum(1 for p in words if p in item_set) for language, item_set in _OTHER_WORDS.items()}
    other = max(others, key=others.get)
    if others[other] >= max(5, 0.03 * len(words)) and others[other] > 1.5 * scores[best]:
        return other, "common words (high reliability)"
    quota = scores[best] / len(words)
    if quota < 0.03:
        return "en", "unknown words: I'll use English"
    second = sorted(scores.values())[-2]
    if scores[best] > 1.5 * max(second, 1):
        return best, "common words (high reliability)"
    return best, "common words (medium reliability)"
