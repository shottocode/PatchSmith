"""Who of the characters of a game is a woman and who a man, when the game itself says it: the sentences of the women
are then translated with the right words also if nobody opens the "Glossary" window (see speakers.py).

Two things say it, without asking any translator:
- the name: a role ("Mother", "Old Man", "Queen Anna") or a given name that only women, or only men, have;
- in the games in English, the sentences of the others: "my sister Anna", "Anna hurt herself", "Where is Anna? She...".
  A sentence counts only if it can hardly be of someone else: one name, one gender, nobody else in it. For a character
  without a telling name there must be two at least; if they do not agree, with one another or with the name, nobody is
  chosen. In the official texts of three games 871 sentences out of 871 were right, and so were the 59 characters out of
  100 that were recognized. Left out after the tests: "Mia has his hair", whose "his" is of another person.
"""
import collections
import re

from . import names as game_names, speakers
from .main_character import MAN, OTHER, WOMAN

ENOUGH = 3  # points for a choice: see _evidence
AGAINST = 10  # one point against for so many in favour is a mistake of the count, more is a doubt

# roles: {language: (for a woman, for a man)}
_ROLE_WORDS = {
    "en": ("mother mom mum mommy mummy mama sister daughter aunt auntie grandma grandmother granny granddaughter niece "
           "queen princess empress duchess countess baroness priestess goddess sorceress enchantress witch lady madam "
           "madame miss mrs ms woman girl wife girlfriend bride widow maid waitress hostess actress heroine nun "
           "mermaid",
           "father dad daddy papa brother son uncle grandpa grandfather granddad grandson nephew king prince emperor "
           "duke baron lord sir mr mister man boy guy gentleman husband boyfriend groom butler waiter schoolboy "
           "policeman salesman businessman fisherman postman"),
    "es": ("madre mamá hermana hija tía abuela reina princesa emperatriz duquesa condesa sacerdotisa diosa bruja "
           "señora señorita mujer chica niña esposa novia camarera monja anciana",
           "padre papá hermano hijo tío abuelo rey príncipe emperador duque conde sacerdote señor hombre chico niño "
           "esposo marido camarero anciano"),
    "fr": ("mère maman soeur sœur fille tante grand-mère mamie reine princesse impératrice duchesse comtesse "
           "prêtresse déesse sorcière madame mademoiselle femme épouse serveuse",
           "père papa frère fils oncle grand-père papi roi prince empereur duc comte prêtre monsieur homme garçon "
           "mari serveur"),
    "de": ("mutter mama schwester tochter tante großmutter oma königin prinzessin kaiserin herzogin gräfin priesterin "
           "göttin hexe frau mädchen ehefrau kellnerin",
           "vater papa bruder sohn onkel großvater opa könig prinz kaiser herzog graf priester herr mann junge "
           "ehemann kellner"),
    "it": ("madre mamma sorella figlia zia nonna regina principessa imperatrice duchessa contessa sacerdotessa dea "
           "strega signora signorina donna ragazza bambina moglie cameriera suora vecchia",
           "padre papà fratello figlio zio nonno re principe imperatore duca conte sacerdote signore uomo ragazzo "
           "bambino marito cameriere vecchio"),
    "pt": ("mãe mamãe irmã filha tia avó vovó rainha princesa imperatriz duquesa condessa sacerdotisa deusa bruxa "
           "senhora senhorita mulher garota menina esposa garçonete freira",
           "pai papai irmão filho tio avô vovô rei príncipe imperador duque conde sacerdote senhor homem garoto "
           "menino esposo marido garçom"),
    "ja": ("母 お母さん 母さん ママ 姉 お姉さん 姉さん お姉ちゃん 妹 娘 祖母 おばあさん おばあちゃん おばさん 女王 王女 王妃 "
           "姫 お姫様 姫様 皇女 女神 魔女 聖女 巫女 女 少女 女の子 女性 メイド 妻 奥さん",
           "父 お父さん 父さん パパ 兄 お兄さん 兄さん お兄ちゃん 弟 息子 祖父 おじいさん おじいちゃん おじさん 国王 王様 王子 "
           "皇子 男 少年 男の子 男性 執事 夫"),
    "zh": ("母亲 母親 妈妈 媽媽 姐姐 妹妹 女儿 女兒 奶奶 外婆 阿姨 女王 王后 公主 皇后 女神 女巫 女人 女孩 少女 女士 小姐 妻子 "
           "女仆 女僕",
           "父亲 父親 爸爸 哥哥 弟弟 儿子 兒子 爷爷 爺爺 叔叔 国王 國王 王子 皇帝 男人 男孩 少年 先生 丈夫"),
    "ko": ("어머니 엄마 누나 언니 여동생 딸 할머니 아주머니 아줌마 여왕 왕비 공주 여신 마녀 여자 소녀 아가씨 아내 하녀",
           "아버지 아빠 오빠 남동생 아들 할아버지 아저씨 국왕 왕자 황제 남자 소년 남편"),
}
_ROLES = {code: tuple(frozenset(words.split()) for words in both) for code, both in _ROLE_WORDS.items()}
_TOGETHER = ("姉妹", "兄妹", "兄弟", "姐妹", "남매", "자매", "형제", "男女", "父母", "夫妻", "夫婦", "부모", "弟妹",
             "少年少女")  # more than one person
# what can be before a name without being a part of it: the others ("Officer Anna") are followed by a surname too
_TITLE_WORDS = ("king queen prince princess lord lady sir mr mrs ms miss mister madame uncle aunt auntie father mother "
           "brother sister grandma grandpa maid butler").split()

# given names that are not used for the other ones, in any of the languages of the games (no Alex, Andrea, Jean, Sam),
# and are not ordinary words (no Hope, Crystal, Dean)
_WOMEN_WORDS = frozenset((
    "abigail adele adelaide adriana agatha agnes aisha alexandra alice alicia alina alison allison alyssa amanda "
    "amelia amy ana anastasia angela angelica angelina anita ann anna annabelle anne annette annie antonia ariana "
    "astrid audrey barbara beatrice beatrix bella bernadette bertha beth betty bianca bonnie brenda brianna bridget "
    "brigitte britney brittany camilla candice carla carmen carolina caroline cassandra catherine cecilia celia "
    "charlotte chloe christina christine cindy claire clara clarissa claudia clementine colleen constance cordelia "
    "corinne cornelia cynthia daniela danielle daphne debbie deborah deirdre delilah denise diana diane dolores dora "
    "doris dorothy edith edna eileen elaine eleanor elena elisa elisabeth eliza elizabeth ella ellen ellie elsa elsie "
    "elvira emily emma erica erika esmeralda esther ethel eugenia eunice eva evangeline fiona flora freya frida "
    "gabriella gabrielle genevieve georgina geraldine gertrude gina giovanna giulia gladys gloria greta gretchen "
    "guinevere gwen gwendolyn hannah harriet heidi helen helena helga henrietta hermione hilda ida imogen ingrid "
    "irene irina isabel isabella isabelle isadora isolde jacqueline jane janet janice jeanette jenna jennifer jenny "
    "jessica jill joanna joanne josephine judith judy julia juliana julie juliet juliette justine karen karin "
    "katarina kate katherine kathleen kathryn kathy katie katrina katya kayla kimberly kirsten kristin kristina lara "
    "larissa laura lauren lena leona leonora liana lidia lily linda lisa liza lola lorena loretta lorraine louisa "
    "louise lucia lucille lucinda lucy ludmila luisa luna lydia mabel madeleine madeline madelyn magdalena maggie "
    "maisie margaret margot maria marianne marie marilyn marisa marjorie marlene martha martina mary matilda maureen "
    "megan melanie melinda melissa mia michelle mildred millie minerva minnie miranda miriam molly mona monica monika "
    "muriel nadia nadine nancy naomi natalia natalie natasha nellie nicole nina nora norma octavia odette olga olivia "
    "ophelia pamela patricia paula pauline peggy penelope philippa phoebe phyllis polly priscilla rachel ramona "
    "rebecca regina renata rhonda rita roberta rosa rosalie rosalind rosie roxanne ruth sabrina sally samantha sandra "
    "sara sarah scarlett selena selina serena sharon sheila shirley silvia sonia sonja sonya sophia sophie stella "
    "stephanie susan susanna susie suzanne svetlana sybil sylvia sylvie tabitha tamara tania tanya tatiana teresa "
    "tessa thelma theodora theresa tiffany tina trudy ursula valentina valeria valerie vanessa vera veronica victoria "
    "vivienne wanda wendy wilhelmina winifred yolanda yvette yvonne zelda zoe akiko ayako fumiko hanako haruko keiko "
    "kimiko kyoko mariko michiko naoko noriko reiko sachiko sakura sayaka sayuri tomoko yoko yoshiko yukiko yumiko "
    "yuriko junko").split())
_MEN_WORDS = frozenset((
    "aaron abraham adam alan albert alberto alejandro alessandro alexander alfonso alfred allan alvin anders andrew "
    "anthony antoine anton antonio archibald archie arnold arthur augustus barnaby barry bartholomew ben benedict "
    "benjamin bernard bert bill billy bob boris brad bradley brandon brian bruce bruno bryan byron caleb calvin carl "
    "carlos cecil cedric charles chester christopher clarence claudius clifford clint clive conrad craig curtis cyril "
    "cyrus damian damien dan daniel darren dave david dennis derek desmond diego dimitri dirk dmitri dominic donald "
    "doug douglas duncan dustin dwayne dwight ebenezer ed eddie edgar edmund eduardo edward edwin elias elijah emil "
    "enrique enzo eric erik ernest ernesto ernie ethan eugene ezekiel fabian felix ferdinand fernando floyd francesco "
    "francisco franco frank franklin franz fred freddy frederick fritz gary gaston gavin geoffrey george gerald "
    "gerard gideon gilbert giorgio giovanni giuseppe godfrey gordon graham greg gregory guido gunther gus gustav hank "
    "hans harold harry harvey hector heinrich henry herbert herman hermann homer horace horatio howard hubert hugh "
    "hugo humphrey ian igor isaac ivan jack jacob jake james jared jason jasper javier jeff jeffrey jeremiah jeremy "
    "jerome jerry jim jimmy joe joel johann john johnny jon jonah jonas jonathan jorge jose joseph josh joshua juan "
    "julian julius justin karl keith ken kenneth kevin klaus kurt kyle lars larry lawrence leif leon leonard leonardo "
    "leopold leroy lester lewis liam lionel lloyd lorenzo louis lucas lucius ludwig luigi luis luke luther magnus "
    "malcolm manuel marco marcos marcus mario mark martin marvin matt matteo matthew maurice maximilian melvin "
    "michael miguel mike mikhail mitchell mohammed mortimer moses nathan nathaniel ned neil nelson nicholas nick "
    "nigel nikolai norman olaf oliver oscar otto owen pablo paolo patrick paul pedro percival percy pete peter phil "
    "philip phillip pierre ralph ramon randall randolph raphael raymond reginald ricardo richard rick ricky robert "
    "roberto rodney roger roland ronald rudolf rudolph rufus rupert russell salvador salvatore samson samuel scott "
    "sean sebastian sergei sergio seth seymour shaun sigmund silas simon solomon stanley stefan stephen steve steven "
    "stewart stuart sven ted terrence theodore thomas tim timothy tobias todd tom tommy tony travis trevor tristan "
    "ulrich ulysses umberto victor vincent vincenzo vladimir wallace walter warren wilbur wilfred wilhelm william "
    "willy winston wolfgang xavier zachary daisuke haruto hideo hiroshi ichiro kazuo kenichi kenji kenta koji ryota "
    "satoshi shinichi shinji takashi takeshi takumi taro tetsuo toshiro yusuke yuta").split())
_GROUP = re.compile(r"[&+/,\u3001\uff06]|\b(?:and|or|e|y|et|und|ou|oder|vs)\b", re.I)
_HEAD = re.compile(r"\s(?:of|from|in|with|on|at|de|del|della|dello|di|da|do|du|von|der|des|aus|mit|con)\b.*", re.S)
_WHOSE = re.compile(r".*['\u2019]s\s")
# after a Japanese, Chinese or Korean name: a number, a letter, a note, an honorific
_AFTER_NAME = re.compile(r"(?:[\s\dA-Z\uff10-\uff3a]|[(\uff08].*|\u3055\u3093|\u3061\u3083\u3093|\u69d8)+$")
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")


def _role(word, origin="en"):
    """WOMAN or MAN for a word that says it ("queen"), or None."""
    women, men = _ROLES.get(origin) or _ROLES["en"]
    return WOMAN if word in women else MAN if word in men else None


def by_name(name, origin="en"):
    """WOMAN or MAN if the name of a character says it, None if it does not, "" if it says both."""
    if origin in ("ja", "zh", "ko") and game_names.foreign(name):
        bare = _AFTER_NAME.sub("", name)
        ends = [(len(w), kind) for words, kind in zip(_ROLES[origin] + (_TOGETHER,), (WOMAN, MAN, None)) for w in words
                if name.endswith(w) or bare.endswith(w)]
        return max(ends, key=lambda x: x[0])[1] if ends else None
    if _GROUP.search(name):
        return None
    # ("Anna's Mother", "Guard of Anna", "Girl A")
    words = [w.casefold() for w in _WORD.findall(_HEAD.sub("", _WHOSE.sub("", name))) if len(w) > 1]
    if not words:
        return None
    first, last = words[0].split("-")[0], words[-1]
    titled = _role(first, origin) if first in _TITLE_WORDS or origin != "en" else None
    kinds = {_role(last, origin), titled}
    if origin == "en" and last.endswith(("woman", "girl")):  # ("Catwoman")
        kinds.add(WOMAN)
    if first in _WOMEN_WORDS or last in _WOMEN_WORDS and first not in _MEN_WORDS:
        kinds.add(WOMAN)
    elif first in _MEN_WORDS or last in _MEN_WORDS and titled == MAN:  # ("Professor Oliver", "Miss Martin": a surname)
        kinds.add(MAN)
    kinds.discard(None)
    return None if not kinds else kinds.pop() if len(kinds) == 1 else ""


# --- the sentences of the others (in English) -------------------------------------------------------------------------

_SHE = re.compile(r"\b(?:she|her|hers|herself)\b", re.I)
_HE = re.compile(r"\b(?:he|him|his|himself)\b", re.I)
_SENTENCES = re.compile(r"(?<=[.!?\u2026])[\"'\u201d\u2019)]*\s+|[\"\u201c\u201d\u00ab\u00bb;]|\n\s*\n|\s[-\u2013]+\s|"
                        r"\u2014|--|\.\.\.")
# the groups are those that are of the name before them; not "him", nor "his" ("Mia has his hair")
_PRONOUN = re.compile(r"\b(?:(she|he)|(herself|himself|(?:her|his) own)|him|his|hers?)\b")
# "Tell John she is here", "John thinks she": the pronoun is of someone else, or nobody knows
_TOLD = re.compile(r"\b(?:tell|told|ask|asked|remind|reminded|warn|warned|inform|informed|show|showed|let|make|give|"
                   r"gave)\s+(?:\w+\s+)?$", re.I)
_SAYS = re.compile(r"\b(?:says?|said|thinks?|thought|knows?|knew|told|tells|believes?|believed|hopes?|claims?|claimed|"
                   r"means?|meant|wish|wishes|feels?|felt|sure|asks?|asked|swears?|swore|hears?|heard|suspects?|"
                   r"insists?|wonders?)(?: (?:that|if|what|how|why|where|when|whether))?\s*$")
_RELATIVES = ("sister|daughter|aunt|niece|mother|mom|mum|wife|girlfriend|grandma|grandmother|granddaughter|"
              "brother|son|uncle|nephew|father|dad|husband|boyfriend|grandpa|grandfather|grandson")
_PERSONS = _RELATIVES + "|woman|girl|lady|queen|princess|man|boy|guy|king|prince"
_OTHER_PERSON = re.compile(r"\b(?:%s|men|women|kid|child|baby|friend|boss|cousin|who|whose|nobody|(?:some|any|every)"
                           r"(?:one|body))\b|(?<![\w'\u2019])[A-Z]\w+" % _PERSONS)
# the words that begin a sentence, besides those in lowercase in the game's texts: not names
_OPENING_WORDS = frozenset((
    "a after an and as at ask because before but did do does for have has how i if in is it my no of on once our "
    "please since so tell that the then there this to until was we well were what when where while why with yes you "
    "your").split())
# (not "Mrs. Brown", who can be the wife of Brown)
_TITLE = re.compile(r"(?:^|\W)(King|Queen|Prince|Princess|Lord|Lady|Sir|Uncle|Aunt|Brother|Sister|Father|Mother)\s+$")
_KIN = re.compile(r"\b(?:my|your|his|her|our|their)\s+(?:\w+\s+)?(%s)\s+$" % _RELATIVES, re.I)
_IS = re.compile(r"\s+(?:is|was)\s+(?:(?:only|just|really|still|also)\s+)?(?:an?|the|my|your|his|her|our|their)\s+"
                 r"(?:\w+\s+){0,2}?(%s)(?=\W*$|,|\s+(?:of|in|who|that|and|to|from|with|at|here|now|for)\b)" % _PERSONS,
                 re.I)
_UNREAL = re.compile(r"\b(?:not|if|wish|like|imagine|pretend|dressed)\b|n['\u2019]t\b", re.I)
_WHEN = re.compile(r"\b(?:when|while|if|as|since|because|though|although|after|before|once|until)\s+\w", re.I)


def _genders(text):
    return [kind for kind, words in ((WOMAN, _SHE), (MAN, _HE)) if words.search(text)]


def _others(text, common):
    """True if a piece of a sentence speaks of someone else too: a word with a capital letter, a person."""
    for m in _OTHER_PERSON.finditer(text):
        if m.start() or m.group().casefold() not in common or not m.group()[0].isupper():
            return True
    return False


def _evidence(sentence, following, start, end, common):
    """(WOMAN or MAN, points) of what a sentence says of the character whose name is there, from start to end; None if
    nothing, or if it is not sure of whom. following: the sentence after it."""
    before, after = sentence[:start], sentence[end:]
    if re.match(r"['\u2019]s?\b", after) or re.search(r"\bthe\s+$", before, re.I):  # ("Anna's brother"; a ship)
        return None
    title, kin, is_ = _TITLE.search(before), _KIN.search(before), _IS.match(after)
    if title:
        return _role(title.group(1).casefold()), 2
    if kin and not _TOLD.search(before[:kin.start()]):
        return _role(kin.group(1).casefold()), 2
    if is_ and not _UNREAL.search(sentence) and not sentence.endswith("?"):
        return _role(is_.group(1).casefold()), 2
    genders = _genders(sentence)
    called = re.match(r"\s*[,!]", after) and not _WHEN.search(before)  # ("Hey Anna, he is here")
    if len(genders) > 1 or called or _others(before, common):
        return None
    if genders:
        pronoun = _PRONOUN.search(after)
        between = after[:pronoun.start()] if pronoun and pronoun.lastindex and not _genders(before) else ""
        if not between.strip() or _others("." + between, common) or _SAYS.search(between):
            return None
        if pronoun.group(1):
            return None if _TOLD.search(before) else (genders[0], 1)
        return genders[0], 2
    # "Where is Anna? She...", but not "Thanks, Anna. She..." nor "Anna? She..."
    if re.match(r"(?:She|He|Her|His)\b", following) and re.search(r"\w", before + after) and not _others(
            "." + after, common) and (re.search(r"\w", after) or not re.search(r",\s*$", before)):
        genders = _genders(following)
        return (genders[0], 1) if len(genders) == 1 else None
    return None


def by_texts(texts, lines, actors=None):
    """{name: [(WOMAN or MAN, points, sentence)]} of the characters, from the sentences that the others say."""
    common = game_names.common_words(t for t in texts if " " in t) | _OPENING_WORDS
    called = [n for n, _count in speakers.names(lines) if n[:1].isupper() and not game_names.ordinary(n, common)]
    if not called:
        return {}
    some = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(re.escape(n) for n in sorted(called, key=len, reverse=True)))
    output, seen = collections.defaultdict(list), set()
    for text in dict.fromkeys(texts):
        shown = speakers.readable(text, actors)
        if not some.search(shown):
            continue
        sentences = [" ".join(s.split()) for s in _SENTENCES.split(shown) if s and s.strip()]
        for pair in zip(sentences, sentences[1:] + [""]):
            found = list(some.finditer(pair[0]))
            who = {m.group() for m in found}
            if len(who) != 1 or pair in seen or who & set(lines.get(text) or ()):  # (of themselves they can joke)
                continue
            seen.add(pair)
            said = _evidence(*pair, found[-1].start(), found[-1].end(), common)
            if said:
                output[who.pop()].append(said + (" ".join(pair),))
    return output


def recognize(texts, lines, origin, actors=None):
    """{name: WOMAN or MAN} of the characters that the game says. texts: all those of the game; lines: see speakers;
    actors: {number: name} of RPG Maker."""
    origin = (origin or "").split("-")[0]
    said = by_texts(texts, lines, actors) if origin == "en" else {}
    output = {}
    for name, _count in speakers.names(lines):
        named, points = by_name(name, origin), collections.Counter()
        for kind, value, _sentence in said.get(name, ()):
            points[kind] += value
        for kind, other in OTHER.items():
            agree = points[kind] >= AGAINST * points[other]
            if named == kind and (agree or points[other] < 2) or named is None and agree and points[kind] >= ENOUGH:
                output[name] = kind
    return output
