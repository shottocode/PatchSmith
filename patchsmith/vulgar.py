"""Vulgar words that the translator made up. Seen with the local translator's Fast model: "I'm a lucky duck" became an
insult in Italian. A translation with a vulgar word is rejected if the original has nothing of the kind (see
backend.translation_problems): it is asked again, and a saved one is redone.

The two lists are different on purpose. In a translation only the words that are vulgar whatever they mean count: not
those with a harmless meaning too (in Italian "scopare", in Spanish "zorra", in German "Schwanz"). In the original,
instead, anything that may have been the reason is enough, in any language: insults, curses, dung, brothels. So a rude
character stays rude."""
import re

# {language: the words, as a regular expression for the whole word}
_WORDS = {
    "en": r"(?:mother)?fuck\w*|(?:bull|horse|dip)?shit(?:s|ty|head\w*|ting)?|cunts?|bitch(?:es|y|ing)?|assholes?|"
          r"whores?|sluts?|slutty|dickheads?|nigg(?:er|a)s?|faggots?|wankers?",
    "it": r"cazz(?:o|i|at[ae]|ut[oaie]|on[ei])|\w*cazzo|incazz\w+|stronz(?!io\b)\w+|"
          r"troi(?:a|e|ett[ae]|on[ae]|ai[oe]?)|puttan(?!esc)\w+|(?:s|im)?merd\w+|"
          r"vaffanculo|fanculo|affanculo|fott(?:ut\w+|er\w*|it\w*|iamo|ono|e|i|o)|incul(?![ct])\w+|"
          r"cul(?:o|i|on[ei])|coglion\w+|minchi(?:a|e|at[ae]|on[ei])|fig(?:a|he|hett[ae])|fica|pompin[oi]|"
          r"sborr\w+|mignott\w+|bagasc[ei]\w*|baldracc\w+|sgualdrin\w+|cag(?:are|at[aeoi]|one|oni)|froci\w*|"
          r"ricchion\w*|negr[oaie]|porco ?dio|dio (?:cane|porco)|porca madonna",
    "es": r"put(?:[ao]s?|ada|adas|ero|eros|ón|ona)|hijoputa|mierd\w+|jod(?:er|erse|ete|id[oa]s?|an|e|as?)|coños?|"
          r"foll(?:ar|arte|arse|ada|adas|ado)|cojon\w+|cojón|cabr[oó]n\w*|gilipollas?|pendej\w+|"
          r"ching(?:ar|ada|ado|a|ue|uen)\w*|maric(?:ón|on(?:es|a|azo))|cag(?:ar|arse|ada|adas|ado)|culer[oa]s?|"
          r"furcias?",
    "fr": r"put(?:e|es|ain|ains|asse|asses)|(?:em|dé)?merd\w+|conn(?:ards?|asses?|eries?|es?)|"
          r"con(?! carne)s?|salopes?|salopards?|encul\w+|bites?|couill\w+|"
          r"foutre|chier|chiante?s?|(?<!pique[-\u2011 ])niqu(?:e|er|é\w*|ez)|pédés?|pétasses?|"
          r"branl(?:er|ée?s?|eu\w+|ette\w*)|bougnoules?|négros?",
    "de": r"\w*schei(?:ß|ss)\w*|beschissen\w*|(?:ge|ver|ab|rum)?fick\w*|\w*arschl[oö]ch\w*|arsch\w*|verarsch\w*|"
          r"hure|huren\w*|hurens\w+|\w*fotzen?|schlampen?|wichs\w*|nutten?|(?:ver|ange)?piss(?:en|t|e|er)?|"
          r"kanaken?|schwuchteln?",
    "pt": r"put(?:a|as|aria|arias|edo)|merd\w+|caralh\w+|porras?|fod(?:er|erse|a|am|e|id[oa]s?|eu|endo)|"
          r"cuz(?:ão|ões|ona)|b[ou]ceta(?! de pandora)s?|conas?|pirocas?|punhet\w+|cag(?:ar|ada|adas|ado|ão)|"
          r"paneleiros?|cabr(?:ão|ões|ona)|viados?",
    "ru": r"(?:на|по|о|до|ни)?ху(?!ен\b)[йеёяию]\w*|\w{0,4}пизд\w*|бля(?:д\w*|ть)?|"
          r"(?:за|вы|на|у|про|отъ?|подъ?|до|разъ?|съ|въ|объ?|при|по|долбо)?[её]б(?:а|у|и|о|л|н|ё|т)\w*|"
          r"сук(?:а|ин\w*)|говн\w*|шлюх\w*|жоп\w*|муда(?:к|ч)\w*|мудил\w*|г[ао]ндон\w*|пид[ао]р\w*",
    "pl": r"\w{0,4}kurw\w*|chuj\w*|\w{0,4}pierd(?:ol|al)\w*|(?:za|wy|po|u|od|prze|roz|do)?jeb(?:a|i|n|ł|ie)\w*|"
          r"dziwk\w*|gówn\w*|cip(?:a|y|ę|ka|ki)|suk(?:a|insyn\w*)|dup(?:a|y|ę|ie|ą|ek|sko)",
}
# The original has a reason for it: one of these English words, also with the usual endings (curses, insults, sex, dung,
# animals used as insults)...
_ENGLISH_WORDS = """frick frig freak crap hell heck arse arsehole butthole buttock bum bottom behind backside rear rump
    booty tail tush whore slut slag tart tramp hussy harlot wench strumpet trollop floozy skank hooker prostitute
    courtesan concubine escort brothel bordello pimp streetwalker dick dickhead prick cock cocksuck schlong bollock puss
    twat screw bugger shag bang sex fornicate hump suck jizz wank toss piss pee urin poo poop dung turd feces
    faeces excrement dropping defecat dump toilet latrine bastard jerk moron dumb stupid fool dolt scum swine pig
    mongrel dog blasted weasel worm trash punk creep scoundrel rascal villain wretch snake douche git sod prat nigger
    nigga negro fag faggot queer gay homo kick god gosh swear chick chicken kennel lewd perv
    pervert rapist rape penis vagina semen sperm orgasm erection crotch groin genital testicle nipple boob breast naked
    nude feck branch bough twig"""
# ...one of these, as it is...
_EXACT_WORDS = """ass asses badass jackass dumbass smartass fatass kickass asshole assholes asshat asswipe butt butts
    ho hoe hos hoes dong balls ballsy nuts cum cums cumming cumshot tit tits titty titties anus anal rectum manure guano
    bloody vermin garbage rubbish nonsense baloney rat rats cur curs geez jeez jesus christ goodness dang darn darned
    curse curses cursed cursing sworn hot babe babes hussies pussies crappy slutty horny kinky
    wtf stfu omfg gtfo lmao lmfao ffs milf shite bollocks arsed
    kurva kurvy kurvo hovno hovna hovní prdel prdele píča píčo čurák sakra szar szarok fasz faszom picsa picsába geci
    baszd baszni baszki segg jävla jävel jävlar skit skiten fitta horunge kuk kuken lort faen helvete helvede dritt
    vittu vitun perkele saatana paska huora pizda căcat curvă muie futut kut klootzak klote hoer hoeren neuken lul kont
    godverdomme siktir sikerim sikik orospu amına piç boktan göt anjing bangsat kontol memek ngentot jancuk pelacur
    brengsek sialan lồn cặc đĩ cứt đéo địt
    schwanz dreck drecksack mistkerl miststück sau schwein penner depp zorra zorras perra perras perro cerdo cerda polla
    pollas verga culo culos negro negra negros negras pinche hostia carajo capullo cochino puerca bosta cacete vadia cul
    droga vaca bordel foutu foutue nègre nègres salaud saloperie gueule garce cochon porca porco porci cagna zoccola
    culetto sedere accidenti zut troie ilium ilion"""
# ...one that begins like this...
_BEGINNING_WORDS = """idiot imb[eé]cil maldit maledett maledizion dannat bastard bâtard cr[eé]tin abruti enfoiré stupid
    scem desgra[cç]iad verdammt verflucht trott?el blödmann vagabund trojan troja troy tr[oó]ia iliad masturbat rapey
    cholern gn[oó]j"""
# ...one with a part hidden ("f***", "sh!t", "@#$%!"), or one of these parts of words, also in the other alphabets
_HIDDEN = (r"\b[a-z]+\*+[a-z]+|\b[a-z]\*{2,}|\bf[-_@#$%*.]{1,3}(?:c?k|ed|er|ing)|\bsh[!1@#]t|\bb[!1@#]tch|"
           r"\ba[$@#]{2}|\bblow[- ]?job|\ba-hole|\bson of a b\b|"
           r"(?=[@#$%&*!]*[@#$])(?=[@#$%&*!]*[%&*!])[@#$%&*!]{4,}|\bs\.o\.b\b")


def _with_endings(word):
    """The word with the usual endings, also with the last letter twice ("sodding")."""
    twice = word[-1] + "?" if re.search(r"[^aeiou][aeiou][bdgmnpt]$", word) else ""
    return word + twice


_REASONS = re.compile(
    r"\b(?:(?:%s)(?:s|es|d|ed|er|ers|ing|in|y|ty|ily|ish|ness)?|%s)\b|\b(?:%s)|%s|"
    r"fuck|shit|damn|dammit|cunt|bitch|" % (
        "|".join(map(_with_endings, _ENGLISH_WORDS.split())), "|".join(_EXACT_WORDS.split()),
        "|".join(_BEGINNING_WORDS.split()), _HIDDEN) +
    r"(?<![やぼ])くそ|(?<![ァ-ヶー])(?:クソ|ケツ|アホ|クズ|カス(?![ァ-ヶー])|バカ(?![ンラ]))|糞|畜生|ちくしょう|チクショウ|"
    r"ちんこ|チンコ|ちんぽ|チンポ|まんこ|マンコ|ペニス|オナニ|ヤリマン|あばずれ|売女|売春|娼婦|ビッチ|ババア|尻|おしり|うんこ|ウンコ|うんち|ウンチ|"
    r"馬鹿|ばか(?![りる])|阿呆|あほ|野郎|(?:この|その|あの|ばか|バカ|くそ|クソ)やろう|貴様|きさま|てめ[えぇー]|死ね|死ネ|くたばれ|黙れ|"
    r"ふざけ|くず(?![れしさすっ])|屑|淫|精液|変態|犯[すしさ]|セックス|ヤっ|やれやれ|ちぇっ|(?<![てで])しまった|ムカつ|トロイ[アの人]|"
    r"操(?![作纵縱控场場心练練])|肏|他妈|他媽|他娘|妈的|媽的|婊|[装裝牛傻煞]逼|屄|屌|狗屎|[混浑][蛋账帐]|王八|鸡巴|雞巴|贱|賤|屎|粪|"
    r"妓|强奸|強姦|屁|该死|該死|去死|滚(?![动轮烫筒石])|滾(?![動輪燙筒石])|笨|蠢|变态|變態|人渣|特洛伊|"
    r"씨발|시발|씨팔|새끼|병신|젠장|좆|지랄|창녀|존나|개년|미친|썅|똥|엉덩|빌어먹|제기랄|닥쳐|꺼져|망할|바보|멍청|변태|놈|트로이|"
    r"γαμ|μαλακ|σκατ|πουτ|αρχίδ|κωλο|κώλο|τρο[ίι]α|หี|ควย|เหี้ย|เย็ด|สัส|สัตว์|กะหรี่|แม่ง|ขี้|ตูด|"
    r"كس|زب|شرموط|قحب|خرا|نيك|لعن|مؤخرة|זונה|חרא|כוס|זין|שרמוט|תחת|चूत|लंड|मादर|रंडी|भोसड़|गांड|साला|कुत्त|"
    r"\b(?:срак|лайн|курв|лярв|(?:на|по|о|до)?хер|ч[её]рт(?![её]ж|ог)|дерьм|сволоч|гад(?!а[лтюн]|ж)|урод|ублюд|мраз|"
    r"мерзав|скотин|дрян|твар|задниц|(?:за|от|вы|пере)?трах|стерв|сук|черв|собак|проклят|идиот|дура|"
    r"трои|троя|трою|троян)", re.I)
# the words of the lists that in another language are ordinary ones ("with", "stays"), if another word follows
_ORDINARY = {"con", "fica"}
_compiled, _allowed = {}, set()


def _pattern(language):
    if language not in _compiled:
        _compiled[language] = re.compile(r"(?<![^\W_])(?:%s)(?![^\W_])" % _WORDS[language], re.I)
    return _compiled[language]


def _reason(original):
    return bool(_REASONS.search(original)) or any(
        m.group().casefold() not in _ORDINARY or not re.match(r"\s*\w", original[m.end():])
        for language in _WORDS for m in _pattern(language).finditer(original))


def allow(translations):
    """The translations of the user's glossary for the game being translated: a word chosen there is not made up."""
    _allowed.clear()
    _allowed.update(w.casefold() for v in translations if isinstance(v, str) for w in re.findall(r"[^\W_]+", v))


def invented(original, translated, dest):
    """The vulgar word of a translation whose original has nothing vulgar; "" if there is none, or for a language that
    is not in the list."""
    language = dest.split("-")[0]
    found = [m.group() for m in _pattern(language).finditer(translated)] if language in _WORDS else []
    if not found or _reason(original):
        return ""
    there = original.casefold()  # (a name: "Rio Negro")
    return next((word for word in found if word.casefold() not in there and not any(
        len(w) > 3 and w[:-1] in word.casefold() for w in _allowed)), "")
