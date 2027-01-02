"""Names of the game not to translate: the studio and the title ("Cup Dog Games" does not become
"Giochi di cani da coppa").

They are read without changing anything:
- from Unity: app.info in the _Data folder (first line the company, second the product);
- from the version information of the game's executables (CompanyName and ProductName, as Windows shows them
  in Properties > Details): they are read as data, the program is not started;
- from Steam: the game's name in its manifest, if the game is installed from Steam.

They end up in the game profile (profile["do_not_translate"]) and Project protects them like the game's codes
(text.protect).
"""
import collections
import os
import re
import sys

from . import language

# company forms at the end of the name: the game usually writes the name without them ("Cup Dog Games", not "... LLC")
_LEGAL_FORM = re.compile(r"[\s,]+(?:llc|l\.l\.c\.|inc\.?|ltd\.?|limited|gmbh|s\.?r\.?l\.?|s\.?p\.?a\.?|"
                               r"co\.?|corp\.?|corporation|ab|oy|kk|k\.k\.|pty\.? ltd\.?|bv|b\.v\.|sas|s\.a\.)$", re.I)
# names that say nothing about the game (default values of Unity or of the tools)
_GENERIC = {"defaultcompany", "unity", "unity technologies", "unity technologies aps", "microsoft corporation",
             "game", "gioco", "my project", "new unity project", "unknown", "none",
             "bootstrappackagedgame", "epic games", "epic games, inc.", "unreal engine", "nw.js", "nwjs", "electron",
             "github, inc.", "the nw.js community", "yoyo games ltd", "gamemaker", "mono", "monogame",
             # utility programs next to the game (Epic Online Services, Xbox/Microsoft Store, Blizzard)
             "epic online services bootstrapper", "microsoft game launch helper", "blizzarderror"}
_GENERIC = {g.rstrip(".") for g in _GENERIC}  # compared without the final period (as _good cleans them)
MAX_EXECUTABLES = 3


def _good(name):
    """The cleaned name, or None if it is of no use (empty, generic, too short or long, only digits)."""
    if not isinstance(name, str):
        return None
    name = " ".join(name.replace("\x00", " ").split()).strip(" .,;:-©®™")
    if not 2 <= len(name) <= 60 or not re.search(r"[^\W\d_]", name) or name.lower() in _GENERIC:
        return None
    if " " not in name and len(name) < 4:  # short acronyms ("GM", "UE"): too easy to find inside the texts
        return None
    return name


def _variants(name):
    """The name and, if any, the same without the company form ('Cup Dog Games LLC' -> also 'Cup Dog Games')."""
    name = _good(name)
    if not name:
        return []
    output = [name]
    short = name
    for _ in range(3):  # several forms in a row too: 'SQUARE ENIX CO., LTD.' -> 'SQUARE ENIX'
        stripped = _LEGAL_FORM.sub("", short).rstrip(" .,")
        if stripped == short:
            break
        short = stripped
    short = _good(short)
    if short and short != name:
        output.append(short)
    return output


def exe_version(path):
    """{'CompanyName': ..., 'ProductName': ...} from the version information of a Windows executable (read
    as data with the Windows functions: the program is not started). Empty dictionary if there is none."""
    if not sys.platform.startswith("win"):
        return {}
    try:
        import ctypes
        from ctypes import wintypes
        version = ctypes.WinDLL("version", use_last_error=True)
        version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        version.GetFileVersionInfoW.restype = wintypes.BOOL
        version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                            ctypes.POINTER(wintypes.UINT)]
        version.VerQueryValueW.restype = wintypes.BOOL
        size = version.GetFileVersionInfoSizeW(path, None)
        if not size:
            return {}
        data = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(path, 0, size, data):
            return {}
        pointer, length = ctypes.c_void_p(), wintypes.UINT()
        codes = []
        if version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(pointer),
                                   ctypes.byref(length)) and pointer.value and length.value >= 4:
            words = (wintypes.WORD * (length.value // 2)).from_address(pointer.value)
            codes = ["%04x%04x" % (words[i], words[i + 1]) for i in range(0, len(words) - 1, 2)]
        output = {}
        for code in list(dict.fromkeys(codes + ["040904b0", "040904e4", "000004b0"])):
            for key in ("CompanyName", "ProductName"):
                if key in output:
                    continue
                if version.VerQueryValueW(data, "\\StringFileInfo\\%s\\%s" % (code, key),
                                           ctypes.byref(pointer), ctypes.byref(length)) \
                        and pointer.value and length.value:
                    value_ = ctypes.wstring_at(pointer.value, length.value).split("\x00")[0].strip()
                    if value_:
                        output[key] = value_
        return output
    except (OSError, AttributeError, ValueError):
        return {}


def _executables(folder):
    """The game's executables in its folder (not installers, crash reporters and the like), largest first."""
    from .steam import _GENERIC_EXECUTABLES
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".exe") and not _GENERIC_EXECUTABLES.match(n)]
    except OSError:
        return []
    paths = [os.path.join(folder, n) for n in names if os.path.isfile(os.path.join(folder, n))]

    def size(p):
        try:
            return os.path.getsize(p)
        except OSError:
            return 0
    return sorted(paths, key=size, reverse=True)[:MAX_EXECUTABLES]


def names_of_game(folder, log=None):
    """The names not to translate for the game in the folder (see above), without duplicates. Raises no errors: a
    name that cannot be read is skipped."""
    found = []
    try:
        from . import language_unity
        data = language_unity.data_folder(folder)
        if data:
            found += [n for n in language_unity.company_product(data) if n]
    except (OSError, ValueError):
        pass
    for exe in _executables(folder):
        info = exe_version(exe)
        found += [info.get("CompanyName"), info.get("ProductName")]
    try:
        from . import steam
        installed = steam.game_installed(folder)
        if installed:
            found.append(installed.get("name"))
    except Exception:  # noqa: BLE001 - Steam missing or unreadable: do without it
        pass
    output = []
    for name in found:
        for variant in _variants(name):
            if variant not in output:
                output.append(variant)
    if log and output:
        log("  Game names kept as they are in the translation: %s" % ", ".join(output))
    return output


def common_words(texts):
    """The words written in lowercase in the texts: a one-word name that also appears that way ('Control', 'mine')
    is an ordinary word of the game, and must be translated."""
    words = set()
    for t in texts:
        if isinstance(t, str):
            words.update(re.findall(r"\b[^\W\d_A-Z]+\b", t))
    return words


# English words for people who have no name of their own, for the games whose lines never say them
_ROLE_WORDS = set(
    "man woman boy girl guy lady kid child baby mom mum mommy mummy mother dad daddy father parent parents brother "
    "sister son daughter uncle aunt auntie grandma grandpa grandmother grandfather cousin wife husband friend stranger "
    "neighbor neighbour teacher professor student principal doctor nurse guard soldier captain officer policeman cop "
    "detective king queen prince princess knight wizard witch hunter thief merchant shopkeeper bartender waiter "
    "waitress cook chef driver pilot sailor priest monk nun monster ghost demon dragon robot computer voice voices "
    "crowd everyone everybody all both someone somebody nobody unknown narrator announcer host boss manager clerk "
    "receptionist secretary customer villager farmer blacksmith innkeeper old young little big mysterious hooded "
    "masked strange shadow figure girls boys men women twins class phone radio television sign letter note maid "
    "servant bandit vendor cashier librarian barista mechanic scientist maiden elder mayor sheriff warrior mage healer "
    "alchemist pirate assassin mercenary apprentice messenger traveler traveller beggar fisherman emperor empress "
    "goblin zombie skeleton creature passenger patient visitor landlord landlady nobleman noblewoman".split())
# the same in the other languages with the Latin alphabet (see roles). Not the words that are also common surnames or
# given names there (Marchand, Bauer, Guerrero, Reina): those have to be in the dialogues
_ROLE_WORDS_OF = {code: set(words.split()) for code, words in {
    "de": "mutter vater mama papa sohn tochter bruder schwester onkel tante großmutter großvater oma opa ehemann "
          "ehefrau mann frau junge mädchen kind kinder alter alte junger wächter wache händler händlerin soldat "
          "kapitän polizist polizistin kommissar detektiv lehrer lehrerin schülerin arzt ärztin krankenschwester "
          "königin prinzessin hexe zauberer magier dieb räuber pirat söldner wirt wirtin kellner kellnerin köchin "
          "fahrer matrose priester mönch nonne diener dienerin verkäufer verkäuferin kunde kundin fremder fremde "
          "unbekannt unbekannter unbekannte nachbar nachbarin dorfbewohner bote bettler stimme stimmen erzähler alle "
          "jemand niemand geist dämon drache roboter menge",
    "fr": "mère père maman papa fils fille frère sœur soeur oncle tante mamie papi mari épouse femme homme garçon "
          "enfant enfants bébé vieux vieil vieille garde soldat capitaine marchande policier policière détective "
          "inspecteur inspectrice professeur élève étudiant étudiante médecin docteur infirmier infirmière roi "
          "princesse sorcier sorcière mage voleur voleuse brigand prêtre nonne serveur serveuse cuisinier cuisinière "
          "aubergiste vendeur vendeuse commerçant commerçante cliente paysan paysanne villageois villageoise étranger "
          "étrangère inconnu inconnue voisine chauffeur pilote majordome servante domestique mendiant mendiante "
          "narrateur narratrice voix foule tous quelqu'un monstre fantôme démon ordinateur",
    "es": "madre padre mamá papá hijo hija hermano hermana tío tía abuelo abuela marido esposo esposa hombre mujer "
          "chico chica niño niña muchacho muchacha bebé viejo vieja anciano anciana joven guardia soldado capitán "
          "mercader comerciante vendedor vendedora policía detective inspector inspectora profesor profesora alumno "
          "alumna estudiante médico médica doctora enfermero enfermera princesa príncipe bruja brujo mago hechicero "
          "ladrón bandido pirata cazador sacerdote monja monje camarero camarera cocinero cocinera tabernero posadero "
          "panadero campesino campesina aldeano aldeana desconocido desconocida extraño extraña vecino vecina "
          "conductor piloto marinero mayordomo criada sirviente sirvienta mendigo narrador narradora voz voces todos "
          "todas alguien nadie monstruo fantasma demonio dragón ordenador multitud",
    "pt": "mãe pai mamãe papai filho filha irmão irmã tio tia avô avó vovô vovó marido esposa homem mulher rapaz "
          "garoto garota menino menina moço moça criança bebê velho velha idoso idosa guarda soldado capitão mercador "
          "comerciante vendedor vendedora policial detetive professora aluno aluna estudante médico médica doutor "
          "doutora enfermeiro enfermeira princesa príncipe rainha bruxa bruxo mago feiticeiro ladrão bandido pirata "
          "caçador padre freira monge garçom garçonete cozinheiro cozinheira taberneiro padeiro camponês camponesa "
          "aldeão fazendeiro desconhecido desconhecida estranho estranha vizinho vizinha motorista piloto marinheiro "
          "mordomo criada empregada mendigo narrador narradora voz vozes todos alguém ninguém monstro fantasma "
          "demônio dragão robô computador multidão",
    "it": "madre padre mamma papà figlio figlia fratello sorella zio zia nonno nonna marito moglie uomo donna ragazzo "
          "ragazza bambino bambina neonato vecchio vecchia anziano anziana guardia soldato capitano mercante "
          "venditore venditrice negoziante poliziotto poliziotta investigatore insegnante maestra professore "
          "professoressa studente studentessa dottore dottoressa medico infermiere infermiera principessa strega "
          "stregone mago ladro bandito pirata cacciatore prete suora cameriere cameriera cuoco cuoca oste locandiere "
          "panettiere contadino contadina sconosciuto sconosciuta straniero straniera vicina autista pilota marinaio "
          "maggiordomo domestica servitore mendicante narratore narratrice voce voci tutti qualcuno nessuno mostro "
          "fantasma demone drago folla",
    "pl": "matka ojciec mama tata syn córka brat siostra wujek ciotka babcia dziadek mąż żona mężczyzna kobieta "
          "chłopiec chłopak dziewczyna dziewczynka dziecko starzec staruszek staruszka strażnik żołnierz kapitan "
          "kupiec handlarz sprzedawca sprzedawczyni policjant policjantka detektyw nauczyciel nauczycielka uczeń "
          "uczennica lekarz lekarka pielęgniarka księżniczka królowa czarownica czarodziej złodziej bandyta pirat "
          "kapłan mnich zakonnica kelner kelnerka kucharka karczmarz kierowca nieznajomy nieznajoma sąsiad sąsiadka "
          "żebrak głos wszyscy ktoś nikt potwór duch smok komputer tłum",
    "tr": "anne abla ağabey amca teyze büyükanne büyükbaba kadın adam çocuk kız bebek muhafız nöbetçi asker tüccar "
          "satıcı polis dedektif öğretmen öğrenci doktor hemşire yabancı komşu cadı büyücü hırsız haydut korsan "
          "prenses kraliçe rahip garson aşçı şoför hancı dilenci anlatıcı ses herkes canavar hayalet ejderha",
}.items()}
# a German noun always has a capital: what shows that it is not a name is the article, or "my", "no"... (after them
# there can be an adjective; after a comma "die" can be "who")
_GERMAN_NOUN = re.compile(
    r"\b(?i:(?<!, )d(?:er|ie|as|en|em|es)|zum|zur|beim|vom|(?:k?ein|[mds]ein|ihr|unser|euer|eur)(?:e[mnrs]?)?|"
    r"diese[mnrs]?)\s+(?:[a-zäöüß]+e[mnrs]?\s+)?([A-ZÄÖÜ][a-zäöüß]+)\b")
_GERMAN_NAMES = {"wolf", "ernst"}  # also nouns
# people's names that are also ordinary words
_GIVEN_WORDS = set(
    "will mark rose grace hope faith joy may june april august art bill jack frank rob pat sue drew grant chase dawn "
    "eve ivy lily daisy violet iris ruby pearl amber crystal jade olive ginger heather holly jasmine penny robin "
    "summer autumn melody harmony charity ray rich dean miles mason cole wade reed cliff glen heath brook ash angel "
    "christian victor max sandy candy cherry honey raven scarlet sienna destiny trinity felicity buddy peter john nick "
    "dick harry tom tony don van guy jean gene carol bob jay kitty laurel myrtle hazel".split()) - {"guy"}

_LINKING_WORDS = {"the", "and", "von", "van", "der", "den", "del", "della", "des", "dos", "los", "las", "bin", "ibn"}
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")


def foreign(text):
    """True if it has letters that neither the code nor the European languages use (Japanese, Russian, Greek...)."""
    return any(ord(c) > 0x2FF and c.isalpha() for c in text)


def ordinary(name, common=()):
    """True if the name of a character is to be translated: made of ordinary words ("Mom", "Old Man"), or in another
    alphabet, that the player could not read. "Eileen" stays as it is. common: the words in lowercase of the dialogues
    (see common_words)."""
    if foreign(name):
        return True
    found = _WORD.findall(name)
    words = [w.lower() for w in found]
    if not words or words[0] in _GIVEN_WORDS:
        return False
    return any(w in _ROLE_WORDS or len(w) > 2 and w not in _GIVEN_WORDS and w not in _LINKING_WORDS and (
        w in common or n and w == found[n]) for n, w in enumerate(words))  # ("Old rope": the second one is not a name)


def roles(dialogues):
    """The words for people without a name of their own in the language of the dialogues, for ordinary() next to
    common_words: those of a list and, in German, the nouns used mostly with an article ("der Bäcker", not "die Anna"
    in a game that says "mit Anna" too). None in English: ordinary() knows them."""
    texts = [t for t in dialogues if isinstance(t, str)]
    code = language.detect(texts)[0]
    words = set(_ROLE_WORDS_OF.get(code, ()))
    if code == "de":
        text = "\n".join(texts)
        uses, every = collections.Counter(_GERMAN_NOUN.findall(text)), collections.Counter(_WORD.findall(text))
        words |= {noun.lower() for noun, n in uses.items() if 2 * n > every[noun]} - _GERMAN_NAMES
    return words


def to_protect(names, common):
    """The game profile's names that really need protecting: multi-word ones always, one-word ones only if they do
    not also appear in lowercase in the game's texts (see common_words)."""
    output = []
    for name in names or ():
        name = _good(name)
        if not name:
            continue
        if " " not in name and name.lower() in common and name.lower() != name:
            continue
        if name not in output:
            output.append(name)
    return output
