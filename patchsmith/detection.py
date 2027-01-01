"""Game engine detection.

Uses the SteamDB rules (FileDetectionRuleSets, MIT license, file data/rules.ini) on the file
paths, plus checks on the first bytes of the files and a second level for web games
(Electron / NW.js / HTML5). Each result has a score and the list of evidence.
"""
import os
import re
import zipfile

try:  # regex tree (internal module of Python 3.11): only needed by the _index prefilter
    from re import _parser as _re_parser
    from re._constants import AT, AT_END, BRANCH, LITERAL, SUBPATTERN
except ImportError:
    _re_parser = None

from . import adapter_godot, archive

DATA_FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
SECTIONS = ("Engine", "Container", "SDK", "AntiCheat", "Launcher", "Emulator", "Evidence")
WEIGHTS = {"Engine": 3, "Container": 3, "SDK": 1, "AntiCheat": 1, "Launcher": 1, "Emulator": 3, "Evidence": 1}
# sections whose result can be the main engine, in order: a PC engine found wins over the console files (a PC game
# with console games inside, e.g. a collection made with Unity, is translated as a PC game)
ENGINE_SECTIONS = ("Engine", "Container", "Emulator", "Console")
MAX_FILE = 200_000
MAX_RULE_POINTS = 15  # cap on the points given by the name rules for each entry
KEY_LENGTH = 12  # maximum number of final characters used as a key by the suffix prefilter
# Dependency installers included in some copies of the game: they say nothing about the engine.
IGNORED_FOLDERS = {"_redist", "_commonredist", "redist", "redistributables", "directx", "vcredist"}

# Advice per engine, shown by the "detect" command and in the log of a game that cannot be translated: only what
# PatchSmith really does today (README.md, "Supported games"), no promises.
ADVICE = {
    "Web": "Supported now: web-json adapter (scan and translate commands).",
    "Electron": "Supported now: web-json adapter (scan and translate commands).",
    "GemShell": "Text and code in an encrypted archive (GemShell): PatchSmith does not bypass developer protections, "
                "so this game cannot be translated.",
    "NWJS": "Supported now: web-json adapter (scan and translate commands).",
    "RPGMaker": "Supported (RPG Maker XP, VX, VX Ace, MV and MZ): PatchSmith translates dialogues, choices, menus and "
                "database in the game's data files, with a backup. Games packed in an encrypted archive (.rgssad, "
                ".rgss2a, .rgss3a) and games made with 2000 or 2003: not supported.",
    "Unity": "Supported: PatchSmith installs and configures BepInEx + XUnity.AutoTranslator, which translates the "
             "texts inside the game (BepInEx 5 for Unity Mono, BepInEx 6 for 64-bit Unity IL2CPP). Unity IL2CPP with "
             "Unity Localization: the text tables in the bundles are translated, without mods.",
    "RenPy": "Supported (Ren'Py 6.18 or newer): PatchSmith reads the dialogues and menus from the game's scripts and "
             "adds the translation as new files (game/patchsmith), without modifying the game's own. Encrypted scripts "
             "and archives in the developer's own format: not supported.",
    "Godot": "Supported (Godot 3 and 4): PatchSmith reads the texts from the game's translation tables or, if it has "
             "none, from its scenes and scripts (without modifying the data package) and adds the translation next to "
             "the executable (override.cfg).",
    "GameMaker": "Supported if the game has external localization files (e.g., Localization/english_*.txt) or if its "
                 "texts are in data.win: PatchSmith translates them with a backup, and of the texts written in the "
                 "code only those that surely appear on the screen. In games compiled with YYC those texts are inside "
                 "the program, and PatchSmith changes it only with your consent (64-bit programs).",
    "Unreal": "Supported (Unreal 4 and 5, also with IoStore) if the paks are not encrypted: PatchSmith translates the "
              ".locres files or, if there are none, the texts of the game's data, and adds a patch pak. Encrypted paks "
              "are not opened: PatchSmith does not bypass developer protections.",
    "XNA": "Supported if the game has localized .NET resources (.resources with satellites): PatchSmith adds "
           "translated satellites without modifying the game files. Text written in the code: not supported yet.",
    "FNA": "Like XNA: localized .NET resources supported.",
    "MonoGame": "Like XNA: localized .NET resources supported.",
    "KiriKiri": "KiriKiri: the game is recognized, but PatchSmith cannot translate it.",
    "WolfRPGEditor": "Wolf RPG Editor: the game is recognized, but PatchSmith cannot translate it.",
    "TyranoBuilder": "Supported (TyranoScript, TyranoBuilder): PatchSmith translates the sentences, the names and the "
                     "choices in the scenario files (.ks), with a backup.",
}
WEB_ENGINES = ("Web", "Electron", "NWJS")
NATIVE_ENGINES = ("Unity", "Unreal", "XNA", "FNA", "MonoGame", "GameMaker", "Godot")

# Signatures in the first bytes: (regex on the path, signature, engine, description)
SIGNATURES = [
    (r"\.pck$", b"GDPC", "Godot", "Godot .pck archive (GDPC)"),
    (r"(?:^|/)(?:data\.win|game\.unx|game\.ios)$", b"FORM", "GameMaker", "data.win GameMaker (FORM)"),
    (r"\.xp3$", b"XP3\r\n", "KiriKiri", "KiriKiri .xp3 archive"),
    (r"\.rpa$", b"RPA-", "RenPy", "Ren'Py .rpa archive"),
    (r"(?:^|/)(?:globalgamemanagers|data\.unity3d|[^/]+\.bundle)$", b"UnityFS", "Unity",
     "Unity asset bundle (UnityFS)"),
    (r"\.utoc$", b"-==--==--==--==-", "Unreal", "IoStore .utoc Unreal"),
    (r"(?:^|/)data/system\.(?:rxdata|rvdata2?)$", b"\x04\x08", "RPGMaker", "Data of RPG Maker XP, VX or VX Ace"),
]

# Games made for a console and run on the PC by an emulator or a port: their texts are in the formats of each game,
# not in those of a PC engine. (regex on the path, console)
CONSOLES = [
    (r"\.xbe$", "Xbox"),
    (r"\.xex$", "Xbox 360"),
    (r"(?:^|/)system\.cnf$|(?:^|/)s[cl][a-z]{2}[-_]\d{3}\.\d{2}$", "PlayStation or PlayStation 2"),  # SLUS_209.46
    (r"(?:^|/)eboot\.pbp$", "PSP"),
    (r"(?:^|/)eboot\.bin$|(?:^|/)param\.sfo$", "PlayStation 3, 4 or Vita"),
    (r"\.dol$|(?:^|/)opening\.bnr$|\.(?:rvz|wbfs|gcm)$", "GameCube or Wii"),
    (r"\.rpx$|\.wud$|\.wux$", "Wii U"),
    (r"(?:^|/)main\.npdm$|\.(?:nso|nca|nsp|xci)$", "Nintendo Switch"),
    (r"\.(?:3ds|cia|cxi)$", "Nintendo 3DS"),
    (r"\.nds$", "Nintendo DS"),
    (r"\.(?:gba|gbc)$", "Game Boy"),
    (r"\.(?:z64|n64|v64)$", "Nintendo 64"),
    (r"\.(?:sfc|smc|nes)$", "NES or SNES"),
]
CONSOLE_ADVICE = ("Game made for a console: its texts are in the game's own formats, which PatchSmith cannot read. "
                  "PatchSmith translates games made with PC engines.")
for _, _console in CONSOLES:
    ADVICE.setdefault(_console, CONSOLE_ADVICE)

WEB_FRAMEWORKS = [
    ("Angular", re.compile(r"(?:^|/)polyfills[-.][\w-]*\.js$|(?:^|/)main[-.][A-Z0-9]{6,}\.js$"), b"ng-version|\xc9\xb5\xc9\xb5|@angular"),
    ("React", None, b"react-dom|__REACT_DEVTOOLS"),
    ("Vue", None, b"__VUE__|vue.runtime"),
    ("Phaser", re.compile(r"(?:^|/)phaser[\w.-]*\.js$", re.I), b"Phaser.Game"),
    ("PixiJS", re.compile(r"(?:^|/)pixi[\w.-]*\.js$", re.I), None),
    ("RPG Maker MV/MZ", re.compile(r"(?:^|/)js/(?:rpg|rmmz)_core\.js$", re.I), None),
    ("TyranoScript", re.compile(r"(?:^|/)tyrano\.js$|(?:^|/)tyrano/plugins/kag/kag[^/]*\.js$", re.I), None),
    ("Construct", re.compile(r"(?:^|/)c[23]runtime\.js$|(?:^|/)c3main\.js$", re.I), None),
]


def load_rules(path=None):
    path = path or os.path.join(DATA_FOLDER, "rules.ini")
    rules = {s: [] for s in SECTIONS}
    section = None
    line_re = re.compile(r"^([^=\[;]+?)(?:\[\])?\s*=\s*(.+?)(?:\s+;.*)?$")
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1]
                continue
            m = line_re.match(line)
            if not m or section not in rules:
                continue
            try:
                rules[section].append((m.group(1).strip(), re.compile(m.group(2), re.I)))
            except re.error:
                pass  # PCRE rule not supported by Python: skip it
    return rules


def _sequences(tree, limit=256):
    """Expands alternatives and simple groups: each sequence is a possible path of a match."""
    sequences = [[]]
    for op, av in tree:
        if op == BRANCH:
            variants = [s for branch in av[1] for s in _sequences(branch, limit)]
        elif op == SUBPATTERN and not av[1] and not av[2]:  # group without its own flags
            variants = _sequences(av[3], limit)
        else:
            variants = [[(op, av)]]  # opaque element: quantifiers, classes, anchors, lookarounds...
        sequences = [s + v for s in sequences for v in variants]
        if len(sequences) > limit:
            raise ValueError("too many options")
    return sequences


def _keys(rx):
    """Necessary conditions for rx.search() to find something in an ASCII path without newlines.

    Set of pairs ("end", s) / ("contains", s), with s in lowercase: if the regex finds something,
    at least one is true for the lowercased path. None if they cannot be deduced: a regex to always try.
    """
    if _re_parser is None or rx.flags & re.MULTILINE:
        return None
    try:
        sequences = _sequences(_re_parser.parse(rx.pattern, rx.flags))
    except (re.error, ValueError, RecursionError):
        return None
    keys = set()
    for seq in sequences:
        if seq and seq[-1] == (AT, AT_END):  # ends with $: the literal right before it counts
            tail = ""
            for op, av in reversed(seq[:-1]):
                if op != LITERAL or av > 127:
                    break
                tail = chr(av).lower() + tail
            if tail:
                keys.add(("end", tail[-KEY_LENGTH:]))
                continue
        stretch = best = ""  # otherwise the longest literal stretch
        for op, av in seq:
            stretch = stretch + chr(av).lower() if op == LITERAL and av <= 127 else ""
            best = max(best, stretch, key=len)
        if not best:
            return None
        keys.add(("contains", best))
    # The weakest condition is enough: "end x.dll" makes "end /x.dll" redundant.
    return {a for a in keys if not any(b != a and _implies(a, b) for b in keys)}


def _implies(a, b):
    """True if every path that satisfies key a also satisfies key b."""
    (kind_a, text_a), (kind_b, text_b) = a, b
    if kind_b == "end":
        return kind_a == "end" and text_a.endswith(text_b)
    return text_b in text_a


def _index(expressions):
    """Prefilter to try many regexes on many paths without calling all of them on each one.

    Returns a function that, given a path, lists in ascending order the indexes of the regexes
    that might find something in it (the others surely not): they must then be verified with search().
    """
    by_ending, by_content, always = {}, {}, []
    for i, rx in enumerate(expressions):
        keys = _keys(rx)
        if keys is None:
            always.append(i)
            continue
        for kind, text in keys:
            (by_ending if kind == "end" else by_content).setdefault(text, []).append(i)
    lengths = sorted({len(t) for t in by_ending})
    contents = list(by_content.items())
    filter_ = re.compile("|".join(map(re.escape, by_content))) if by_content else None
    all_items = list(range(len(expressions)))

    def candidates_for(path):
        # The keys hold for ASCII upper/lower case and with $ only at the end of the string: in the
        # other (very rare) cases all regexes are tried.
        if not path.isascii() or "\n" in path:
            return all_items
        p = path.lower()
        matches = list(always)
        for n in lengths:
            matches += by_ending.get(p[-n:], ())
        if filter_ and filter_.search(p):
            for text, indices in contents:
                if text in p:
                    matches += indices
        return sorted(set(matches))

    return candidates_for


def _filter(expressions, items):
    """For each regex, the paths of items (in the same order) in which search() finds something."""
    candidates_for = _index(expressions)
    found = [[] for _ in expressions]
    for path in items:
        for i in candidates_for(path):
            if expressions[i].search(path):
                found[i].append(path)
    return found


def list_files(folder):
    """Relative paths with / as separator."""
    items = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORED_FOLDERS)
        rel = os.path.relpath(root, folder).replace(os.sep, "/")
        prefix = "" if rel == "." else rel + "/"
        for d in dirs:
            items.append(prefix + d + "/")
        for f in files:
            items.append(prefix + f)
            if len(items) >= MAX_FILE:
                return items, True
    return items, False


def _read_start(path, n=16):
    try:
        with open(path, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def archive_entries(path):
    """The names of the files in an archive (app.asar, package.nw...), [] if it cannot be read."""
    try:
        return list(archive.Archive(path).files)
    except (OSError, ValueError):
        return []


def _electron_archive_first(folder):
    """With both resources/app.asar and resources/app in the game, True if its Electron starts the archive: it does
    since version 15, the one whose executable has the list of switches ("fuses") with at least 6 of them."""
    return len(archive.fuses(folder)) >= 6


def _packed_archive(folder, items, web_roots):
    """The archive that holds the whole web game, page included (Electron's resources/app.asar, NW.js's package.nw or
    the zip appended to the executable), or None. The readable files next to it (those of a launcher, a manual...) are
    not the game, or are only a small part of it."""
    lowercase = {p.lower() for p in items}
    for p in items:
        parent, _, name = p.lower().rpartition("/")
        parent += "/" if parent else ""
        if name == "app.asar" and parent.endswith("resources/"):
            if parent + "app/package.json" in lowercase and not _electron_archive_first(
                    os.path.join(folder, *p.split("/")[:-2])):
                continue  # the game starts from the resources/app folder: the archive is not used
            entries = archive_entries(os.path.join(folder, p))
            page = any(v.lower().endswith((".html", ".htm")) and "node_modules/" not in v for v in entries)
            # an archive with only the code that opens the window and the page outside it: the game is readable
            if page or not entries or all("!/" in r for r in web_roots):
                return p
        elif name == "package.nw" and parent + "package.json" not in lowercase:  # (NW.js prefers the loose files)
            return p
        elif name.endswith(".exe") and (parent + "nw.dll" in lowercase or parent + "nw.pak" in lowercase):
            try:
                with zipfile.ZipFile(os.path.join(folder, p)) as z:
                    if "package.json" in z.namelist():
                        return p
            except (OSError, ValueError, zipfile.BadZipFile):
                continue  # NW.js's own executable, without the game
    return None


# Pages that are not the game: the manual, the documentation for mods (The Binding of Isaac: tools/LuaDocs), licenses.
_NOT_THE_GAME = re.compile(r"(?:^|/)(?:[\w .-]*docs?|documentation|manuals?|help|licen[sc]es?|tools?|sdk|modding)/", re.I)
# What a program needs to show a page as a game: Chromium (Electron, NW.js, CEF), WebView2 or a package.json
_WEB_RUNTIME = re.compile(r"(?:^|/)(?:nw\.(?:dll|pak|exe)|libcef\.dll|webview2loader\.dll|chrome_\d+_percent\.pak|"
                          r"package\.json|package\.nw|[^/]+\.asar)$", re.I)


def _game_pages(items, pages):
    """The pages that can be the game itself. Without the files that show a page as a game, one that is two or more
    folders below a program (.exe) is only a part of a game made with something else."""
    pages = [p for p in pages if not _NOT_THE_GAME.search(p)]
    if any(_WEB_RUNTIME.search(p) for p in items):
        return pages
    programs = {p.rpartition("/")[0] for p in items if p.lower().endswith(".exe")}

    def inside_a_program(page):
        parts = page.split("/")[:-1]
        return any("/".join(parts[:n]) in programs for n in range(len(parts) - 1))
    return [p for p in pages if not inside_a_program(p)]


def _web_framework(folder, items):
    """Recognizes the web frameworks in the folders that contain index.html (also inside .asar)."""
    found = {}
    roots = [p for p in items if p.lower().endswith("index.html") and not re.search(r"node_modules/|(?i:__macosx)/", p)]
    for asar in (p for p in items if p.lower().endswith(".asar")):
        for v in archive_entries(os.path.join(folder, asar)):
            if v.lower().endswith("index.html") and "node_modules/" not in v:
                roots.append(asar + "!/" + v)
    by_file = iter(_filter([file_re for _, file_re, _ in WEB_FRAMEWORKS if file_re], items))
    for name, file_re, content_signature in WEB_FRAMEWORKS:
        evidence = [p for p in next(by_file) if "node_modules/" not in p] if file_re else []
        if not evidence and content_signature:
            signature = re.compile(content_signature)
            for p in items:
                if not p.lower().endswith(".js") or "node_modules/" in p:
                    continue
                try:
                    if os.path.getsize(os.path.join(folder, p)) > 8_000_000:
                        continue
                    with open(os.path.join(folder, p), "rb") as f:
                        if signature.search(f.read()):
                            evidence.append(p)
                            break
                except OSError:
                    continue
        if evidence:
            found[name] = evidence[:3]
    return _game_pages(items, roots), found


# the story of Twine (2, and 1) inside its page
_TWINE = re.compile(rb"<tw-storydata\b|<div\s[^>]*id=[\"']store-?area[\"']", re.I)
MAX_PAGES, MAX_PAGE = 20, 100_000_000  # (a story carries its images inside the page)


def twine_page(folder, pages=None):
    """The page of the game that is a story made with Twine, or None. pages: the ones of the game (relative paths);
    without them, the .html files that are not too deep in the folder."""
    if pages is None:
        pages = [p for p in list_files(folder)[0] if p.lower().endswith((".html", ".htm")) and p.count("/") <= 2]
    for page in pages[:MAX_PAGES]:
        path = os.path.join(folder, *page.split("/"))
        try:
            if os.path.getsize(path) <= MAX_PAGE:
                with open(path, "rb") as f:
                    if _TWINE.search(f.read()):
                        return page
        except OSError:
            continue
    return None


def _framework_inside(container, entries):
    """Like _web_framework, for the files inside the archive of a packed game: (pages, frameworks), by their names."""
    names = [n for n in entries if "node_modules/" not in n]
    found = {}
    for name, file_re, _ in WEB_FRAMEWORKS:
        evidence = ["%s!/%s" % (container, n) for n in names if file_re and file_re.search(n)]
        if evidence:
            found[name] = evidence[:3]
    return ["%s!/%s" % (container, n) for n in names if n.lower().endswith("index.html")], found


def detect(folder):
    """Returns a dictionary with results, web frameworks, web roots and recommendations."""
    rules = load_rules()
    items, truncated = list_files(folder)
    results = {}  # (section, name) -> {"score", "evidence"}

    def _add(section, name, evidence, weight, from_rule=False):
        r = results.setdefault((section, name), {"score": 0, "evidence": [], "from_rules": 0})
        if from_rule:
            weight = max(0, min(weight, MAX_RULE_POINTS - r["from_rules"]))
            r["from_rules"] += weight
        r["score"] += weight
        if len(r["evidence"]) < 4 and evidence not in r["evidence"]:
            r["evidence"].append(evidence)

    all_items = [(s, n, rx) for s in SECTIONS for n, rx in rules[s]]
    candidates_for = _index([rx for _, _, rx in all_items])
    for path in items:
        for i in candidates_for(path):  # same (path, rule) order as comparing with all of them
            section, name, rx = all_items[i]
            if rx.search(path):
                _add(section, name, path, WEIGHTS[section], from_rule=True)

    by_signature = _filter([re.compile(path_re, re.I) for path_re, _, _, _ in SIGNATURES], items)
    for (_, signature, engine, description), paths in zip(SIGNATURES, by_signature):
        for path in paths:
            if _read_start(os.path.join(folder, path)).startswith(signature):
                _add("Engine", engine, "%s: %s" % (description, path), 10)
                break

    # Godot with the data package embedded in the executable ("embed pck" export)
    for path in items:
        if (path.lower().endswith(".exe") and path.count("/") <= 1
                and adapter_godot.has_package(os.path.join(folder, path))):
            _add("Engine", "Godot", "%s (built-in data package)" % path, 10)
            break

    # Unity: Mono or IL2CPP
    if any(p.lower().endswith("gameassembly.dll") for p in items):
        _add("SDK", "UnityIL2CPP", "GameAssembly.dll", 5)
    if any(p.lower().endswith("managed/assembly-csharp.dll") for p in items):
        _add("SDK", "UnityMono", "Managed/Assembly-CSharp.dll", 5)

    # Electron even without LICENSE.electron.txt (often removed): the Chromium files next to resources/app
    lowercase = {p.lower() for p in items}
    if any(p.endswith("chrome_100_percent.pak") for p in lowercase) and \
            any(p.endswith("v8_context_snapshot.bin") or p.endswith("snapshot_blob.bin") for p in lowercase) and \
            any("resources/app" in p for p in lowercase):
        _add("Container", "Electron", "Chromium files and resources/app", 10)
    # encrypted archives: the texts cannot be read without removing a developers' protection (we do not do that)
    for p in items:
        if p.lower().endswith("resources/app/gemshell-assets"):
            _add("Container", "GemShell", "%s (encrypted)" % p, 10)

    web_roots, framework = _web_framework(folder, items)
    if web_roots:
        _add("Engine", "Web", "index.html: %s" % web_roots[0], 4 + len(framework))

    packed = _packed_archive(folder, items, web_roots)
    refusal = archive.refusal(folder, packed) if packed else None
    if packed:
        pages, inside = _framework_inside(packed, archive_entries(os.path.join(folder, *packed.split("/"))))
        web_roots += [p for p in pages if p not in web_roots]
        framework.update((n, e) for n, e in inside.items() if n not in framework)
    if packed and not any(s == "Engine" for s, _ in results):
        _add("Engine", "Web", "%s (packed)" % packed, 4)

    by_console = _filter([re.compile(path_re, re.I) for path_re, _ in CONSOLES], items)
    for (_, console_name), paths in zip(CONSOLES, by_console):
        if paths:
            _add("Console", console_name, paths[0], 10)

    section_order = {s: i for i, s in enumerate(ENGINE_SECTIONS + ("AntiCheat", "SDK", "Launcher", "Evidence"))}
    ordered = sorted(
        ({"section": s, "name": n, "score": v["score"], "evidence": v["evidence"]}
         for (s, n), v in results.items()),
        key=lambda r: (section_order.get(r["section"], 9), -r["score"], r["name"]),
    )
    engines = [r for r in ordered if r["section"] in ENGINE_SECTIONS]
    if packed and (engines[0]["name"] not in WEB_ENGINES + ("RPGMaker", "TyranoBuilder") or any(
            r["name"] in NATIVE_ENGINES for r in engines)):
        packed = None  # the archive of a launcher or of a tool next to a game made with another engine
    best = max((r["score"] for r in engines), default=0)
    advice = []
    for r in engines:  # recommendations only for engines with at least half of the best score
        if r["score"] * 2 >= best and r["name"] in ADVICE and ADVICE[r["name"]] not in advice:
            advice.append(ADVICE[r["name"]])
    is_tyrano = "TyranoScript" in framework or any(r["name"] == "TyranoBuilder" for r in engines)
    refusal = refusal if packed else None
    if refusal or is_tyrano:  # not the advice for the other web games
        advice = [c for c in advice if c not in {ADVICE[n] for n in WEB_ENGINES + ("TyranoBuilder",)}]
        advice.append(refusal or ADVICE["TyranoBuilder"])
    return {
        "main_engine": engines[0]["name"] if engines else None,
        "files_examined": len(items),
        "truncated": truncated,
        "results": ordered,
        "web_roots": web_roots,
        "framework_web": framework,
        "packed": packed,  # the archive with the whole web game (see archive.py), or None
        "packed_refusal": refusal,  # why PatchSmith does not open it (a sentence for the user), or None
        "advice": advice,
    }


ENCRYPTED = ("GemShell",)  # containers that encrypt the game's files: PatchSmith does not open them


def encrypted_container(outcome):
    """The name of the container that encrypts the game's files (e.g. 'GemShell'), or None."""
    return next((r["name"] for r in outcome.get("results", ()) if r["section"] == "Container"
                 and r["name"] in ENCRYPTED), None)


def tyrano(outcome):
    """True for a game made with TyranoScript (TyranoBuilder, TyranoStudio): a web game whose story is in .ks files."""
    return "TyranoScript" in outcome.get("framework_web", ()) or any(
        r["section"] == "Engine" and r["name"] == "TyranoBuilder" for r in outcome.get("results", ()))


def console(outcome):
    """The console the game was made for (e.g. 'Xbox'), if no PC engine was found: it is run by an emulator or a
    port, and its texts are in the game's own formats. Otherwise None."""
    main = next((r for r in outcome.get("results", ()) if r["section"] in ENGINE_SECTIONS), None)
    return main["name"] if main and main["section"] == "Console" else None


def print_summary(outcome, log=print):
    log("Files examined: %d%s" % (outcome["files_examined"], " (truncated list)" if outcome["truncated"] else ""))
    if not outcome["results"]:
        log("No engine detected.")
    labels = {"Engine": "Engine", "Container": "Container", "SDK": "Component", "AntiCheat": "ANTI-CHEAT",
                 "Launcher": "Launcher", "Emulator": "Emulator", "Console": "Console", "Evidence": "Evidence"}
    if console(outcome):
        log("Game made for a console: %s (run by an emulator or a port)" % console(outcome))
    elif outcome["main_engine"]:
        log("Main engine: %s" % outcome["main_engine"])
    elif outcome["results"]:
        log("Engine not recognized (probably proprietary or not in the list).")
    has_engine = bool(outcome["main_engine"])
    components = 0
    for r in outcome["results"]:
        if r["section"] == "Evidence" and has_engine:
            continue  # the clues are only needed if the engine was not recognized
        if r["section"] in ("SDK", "Launcher"):
            components += 1
            if components > 8:
                continue
        log("  [%3d] %-12s %s" % (r["score"], labels.get(r["section"], r["section"]), r["name"]))
        for e in r["evidence"][:2]:
            log("          - %s" % e)
    if outcome["framework_web"]:
        log("Web framework: " + ", ".join(outcome["framework_web"]))
    if any(r["section"] == "AntiCheat" for r in outcome["results"]):
        log("WARNING: anti-cheat detected. Don't use injection tools on this game.")
    if outcome["advice"]:
        log("Recommended route:")
        for c in outcome["advice"]:
            log("  * " + c)
