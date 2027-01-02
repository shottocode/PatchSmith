"""Godot 4 games with Godot's translation tables (adapter_godot).

Usage: python -I test/test_godot.py <test_folder_that_does_not_exist>
- packages written like each version of the engine does (4.0-4.8: formats 2, 3 and 4, in a .pck or embedded in the
  executable, also signed), read with the right contents; those that can't be read refused with the reason
  (encrypted, sparse, other formats, cut, files not where the list says);
- tables: binary resources (RSRC and compressed RSCC), OptimizedTranslation (whole texts and texts compressed with
  smaz, and the newer version), Translation with the messages of 4.0-4.5 and of 4.6 and later (contexts, plurals);
- the script for the game: only what every Godot 4 has;
- flow: Analyze and translate with the fake translator -> override.cfg with the autoload, script and translations next
  to the executable; Reapply; Restore originals with the folder identical (also with a game's own override.cfg);
- Italian table already present: official language, no file written;
- what the player reads when it can't be done: package that can't be read, no tables, override.cfg off.
Godot 3 and the .po files are in test_godot3.
"""
import hashlib
import json
import os
import re
import stat
import struct
import sys
import zlib

try:
    from compression import zstd  # Python 3.14 and later
except ImportError:
    zstd = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import adapter_godot, auto as automatic, detection, project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def _s(text):
    b = text.encode("utf-8") + b"\0"
    return struct.pack("<I", len(b)) + b


class Name(str):
    """A StringName."""


def _variant(v):
    if isinstance(v, bool):
        return struct.pack("<II", 2, v)
    if isinstance(v, int):
        return struct.pack("<Ii", 3, v)
    if isinstance(v, str):
        return struct.pack("<I", 44 if isinstance(v, Name) else 5) + _s(v)
    if isinstance(v, dict):
        return struct.pack("<II", 26, len(v)) + b"".join(_variant(k) + _variant(x) for k, x in v.items())
    if isinstance(v, bytes):
        return struct.pack("<II", 31, len(v)) + v + b"\0" * (-len(v) % 4)
    if isinstance(v, tuple):  # Array
        return struct.pack("<II", 30, len(v)) + b"".join(_variant(x) for x in v)
    if isinstance(v, list):  # PackedInt32Array
        return struct.pack("<II", 32, len(v)) + struct.pack("<%di" % len(v), *v)
    raise TypeError(v)


def resource(kind, properties, compressed=None, script_class=None, external=()):
    """Binary .translation file as Godot 4 writes it (format 6, one internal resource). compressed: the RSCC method;
    script_class and external: parts that a resource with a script of the game has."""
    names = list(properties)
    flags = 2 | (8 if script_class else 0)
    head = struct.pack("<5I", 0, 0, 4, 4, 6) + _s(kind) + struct.pack("<QIQ", 0, flags, 12345)
    head += (_s(script_class) if script_class else b"") + b"\0" * 44
    head += struct.pack("<I", len(names)) + b"".join(_s(n) for n in names) + struct.pack("<I", len(external))
    head += b"".join(_s("Script") + _s(path) + struct.pack("<Q", 777) for path in external)
    internal = _s("local://%s_1" % kind)
    body = _s(kind) + struct.pack("<I", len(names)) + b"".join(
        struct.pack("<I", i) + _variant(properties[n]) for i, n in enumerate(names))
    # the positions count from the start of the file, or of the uncompressed contents (which don't have the "RSRC")
    position = (0 if compressed else 4) + len(head) + 4 + len(internal) + 8
    data = head + struct.pack("<I", 1) + internal + struct.pack("<Q", position) + body
    if compressed is None:
        return b"RSRC" + data
    pieces = [data[i:i + 64] for i in range(0, len(data) // 64 * 64 + 1, 64)]
    pack = {1: zlib.compress, 2: zstd.compress if zstd else bytes}.get(compressed, bytes)
    blocks = [pack(b) for b in pieces]
    return b"RSCC" + struct.pack("<3I", compressed, 64, len(data)) + b"".join(
        struct.pack("<I", len(b)) for b in blocks) + b"".join(blocks) + b"RSCC"


def optimized(texts, local=None):
    """Minimal OptimizedTranslation: one bucket with all the texts; the first compressed with smaz ("the" = code 1)."""
    strings, elements = b"", []
    for i, t in enumerate(texts):
        whole = t.encode("utf-8") + b"\0"
        data = (b"\x01" + b"\xff" + bytes([len(t[3:].encode()) - 1]) + t[3:].encode()) \
            if i == 0 and t.startswith("the") else whole
        elements += [i + 1000, len(strings), len(data), len(whole)]
        strings += data
    properties = {"hash_table": [0], "bucket_table": [len(texts), 0] + elements, "strings": strings}
    if local:
        properties["locale"] = local
    return resource("OptimizedTranslation", properties)


def optimized_new(messages, **options):
    """OptimizedTranslation of the versions after 4.8: [[text, plural forms...], ...], whole texts and offset_table."""
    strings, elements, offsets = b"", [], []
    for i, forms in enumerate(messages):
        elements += [i + 1000, len(offsets), 0, 0]
        offsets.append(len(forms))
        for t in forms:
            offsets += [len(strings), len(t.encode())]
            strings += t.encode()
    return resource("OptimizedTranslation", {"version": 1, "hash_table": [-1, 0], "strings": strings,
                                             "bucket_table": [len(messages), 0] + elements,
                                             "offset_table": offsets}, **options)


def settings(values):
    """project.binary with these settings (yes/no, texts, lists of texts)."""
    def text(t, zero=b""):
        t = t.encode() + zero
        return struct.pack("<I", len(t)) + t + b"\0" * (-len(t) % 4)

    output = b"ECFG" + struct.pack("<I", len(values))
    for name, v in values.items():
        if isinstance(v, bool):
            data = struct.pack("<II", 1, v)
        elif isinstance(v, str):
            data = struct.pack("<I", 4) + text(v)
        else:
            data = struct.pack("<II", 34, len(v)) + b"".join(text(t, b"\0") for t in v)
        output += struct.pack("<I", len(name)) + name.encode() + struct.pack("<I", len(data)) + data
    return output


def _pad(data, n=16):
    return data + b"\0" * (-len(data) % n)


# version of the engine -> (format, "relative" flag in a .pck, "relative" flag embedded in the executable)
ENGINES = {(4, 0, 0): (2, 0, 0), (4, 2, 2): (2, 0, 0), (4, 3, 0): (2, 0, 2), (4, 4, 1): (2, 0, 2),
           (4, 5, 0): (3, 2, 2), (4, 6, 3): (3, 2, 2), (4, 7, 2): (4, 2, 2), (4, 8, 0): (4, 2, 2)}


def package(files, engine=(4, 4, 1), executable=None, pack_flags=0, file_flags=None, base_error=0, fmt=None):
    """The bytes of a .pck, or of the executable with the package embedded, written in the order and with the paddings
    of the engine's export (editor/export/editor_export_platform.cpp of that version).
    pack_flags, file_flags {name: flags}, base_error, fmt: to make packages that must be refused."""
    form, alone, embedded = ENGINES[engine]
    before = executable or b""
    start = before + b"\0" * (len(before) % 8)  # (the engine adds "position % 8" zeros)
    file_flags = file_flags or {}
    contents, entries = b"", b""
    prefix = "res://" if engine < (4, 4, 0) else ""
    for name in sorted(files):
        data, path = files[name], _pad((name if "://" in name else prefix + name).encode(), 4)
        removed = file_flags.get(name, 0) & 2
        entries += struct.pack("<I", len(path)) + path + struct.pack("<QQ", 0 if removed else len(contents), len(data))
        entries += (b"\0" * 16 if removed else hashlib.md5(data).digest()) + struct.pack("<I", file_flags.get(name, 0))
        contents += b"" if removed else _pad(data)
    directory = struct.pack("<I", len(files)) + entries
    flags = (embedded if executable else alone) | pack_flags
    head = b"GDPC" + struct.pack("<5I", fmt or form, *engine, flags)
    if form == 2:
        size = len(start) + len(head) + 8 + 64 + len(directory)
        padding = -size % 16
        base = size + padding - (len(start) if flags & 2 else 0)
        output = start + head + struct.pack("<Q", base + base_error) + b"\0" * 64 + directory
        output += b"\0" * padding + contents
    else:
        size = len(start) + len(head) + 16 + 64
        padding = -size % 16
        base = size + padding - len(start)
        end = size + padding + len(contents)
        directory_at = end + -end % 16 - len(start)
        output = start + head + struct.pack("<QQ", base + base_error, directory_at) + b"\0" * 64
        output = _pad(output + b"\0" * padding + contents) + directory
    if executable:
        output += b"\0" * ((len(output) - len(before) + 12) % 8)
        output += struct.pack("<Q", len(output) - len(start)) + b"GDPC"
    return output


def executable(section_at=None, length=1003):
    """A small Windows program (only the headers), with the "pck" section that the engine's template has. section_at:
    where that section says the package is."""
    sections = [(b".text", 512), (b"pck", section_at or 0)]
    output = b"MZ" + b"\0" * 58 + struct.pack("<I", 128) + b"\0" * 64
    output += b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, len(sections), 0, 0, 0, 240, 0x22) + b"\0" * 240
    for name, at in sections:
        output += name.ljust(8, b"\0") + struct.pack("<4I", 8, 0x1000, 8, at) + b"\0" * 16
    return output + b"\0" * (length - len(output))


def fingerprints(folder):
    output = {}
    for root, _, files in os.walk(folder):
        for n in files:
            with open(os.path.join(root, n), "rb") as f:
                output[os.path.relpath(os.path.join(root, n), folder)] = hashlib.sha256(f.read()).hexdigest()
    return output


def write(folder, files):
    for name, data in files.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    return folder


def error(action, *arguments):
    """The message of the GodotError that the action gives, or None."""
    try:
        action(*arguments)
    except adapter_godot.GodotError as e:
        return str(e)
    return None


def game(folder, with_italian=False, override=None):
    file = {"project.binary": settings({"application/config/name": "Drill"}),
            "assets/translations/translations.en.translation": optimized(
                ["the drill is ready", "Upgrade", "Unlock [color=40ff40]overdrive[/color] mode"]),
            "assets/translations/translations.de.translation": resource("Translation", {
                "locale": "de", "messages": {"UPGRADE": "Verbessern", "READY": "Der Bohrer ist bereit"}})}
    if with_italian:
        file["assets/translations/translations.it.translation"] = optimized(["Pronto"], local="it")
    write(folder, {"drill.exe": package(file, executable=executable())})
    if override is not None:
        with open(os.path.join(folder, "override.cfg"), "w", encoding="utf-8") as f:
            f.write(override)


def check_packages(base):
    """The packages of each version of the engine, with the contents of every file as they were."""
    files = {"project.binary": settings({"application/config/name": "Drill"}),
             "ui.en.translation": optimized(["Play", "Quit"]), "empty.txt": b"",
             "scenes/main.tscn": b"[gd_scene]\n" * 40, "data/a.json": b'{"a": 1}' * 9, "user://seen.txt": b"yes"}
    for engine in ENGINES:
        name = "%d.%d.%d" % engine
        for where, data in (("separate .pck", {"drill.exe": executable(), "drill.pck": package(files, engine)}),
                            ("embedded", {"drill.exe": package(files, engine, executable())})):
            folder = write(os.path.join(base, "%s %s" % (name, where)), data)
            pck = adapter_godot.find_pck(folder)
            wrong = [n for n in files if pck is None or n not in pck.file or pck.read_file(n) != files[n]]
            check("package of Godot %s, %s: every file has its contents" % (name, where),
                  pck and not wrong and len(pck.file) == len(files) and pck.version() == name)
    # signed afterwards: the signature follows the package, so only the "pck" section says where it is
    signed = package(files, (4, 2, 2), executable(section_at=1003)) + b"signature" * 50
    folder = write(os.path.join(base, "signed"), {"drill.exe": signed})
    pck = adapter_godot.find_pck(folder)
    check("package embedded in a signed executable: found from its section, and the engine is recognized",
          pck and pck.read_file("data/a.json") == files["data/a.json"]
          and detection.detect(folder).get("main_engine") == "Godot")

    # files that are not to be read as they are
    path = os.path.join(base, "flags.pck")
    write(base, {"flags.pck": package(files, (4, 6, 3), file_flags={
        "empty.txt": 2, "data/a.json": 1, "scenes/main.tscn": 4})})
    pck = adapter_godot.Pck(path)
    check("removed files left out; encrypted ones and patches of other packages refused",
          "empty.txt" not in pck.file and "is encrypted" in (error(pck.read_file, "data/a.json") or "")
          and "changes to a file of another package" in (error(pck.read_file, "scenes/main.tscn") or "")
          and "no longer in it" in (error(pck.read_file, "missing.txt") or ""))


def check_refusals(base):
    """What can't be read is refused with its reason, never read wrongly."""
    files = {"file%d.txt" % i: (b"text number %d " % i) * (20 + i) for i in range(9)}
    good = package(files, (4, 5, 0))
    old = b"GDPC" + struct.pack("<4I", 1, 2, 1, 5) + b"\0" * 64 + struct.pack("<I", 0) + b"\0" * 64
    for name, data, words in (
            ("encrypted list", package(files, pack_flags=1), "file list is encrypted"),
            ("sparse bundle", package(files, (4, 7, 2), pack_flags=4), "sparse bundle"),
            ("Godot 2", old, "made with Godot 2"),
            ("format of the future", package(files, (4, 8, 0), fmt=5), "too new"),
            ("list cut", package(files, (4, 4, 1))[:300], "incomplete or damaged"),
            ("list at the end cut", good[:-200], "incomplete or damaged"),
            ("header cut", good[:50], "incomplete or damaged"),
            ("absurd number of files", good[:-500] + b"\xff" * 500, "incomplete or damaged"),
            ("contents cut", package(files, (4, 4, 1))[:-2500], "not where its list says"),
            ("wrong file base", package(files, (4, 2, 2), base_error=-32), "not where its list says")):
        path = os.path.join(base, "refused.pck")
        write(base, {"refused.pck": data})
        said = error(adapter_godot.Pck, path)
        check("refused, %s: %s" % (name, said), said and words in said)
    # one damaged file: the package can be read, that file can't
    data = package(files, (4, 5, 0))
    at = data.index(files["file4.txt"])
    write(base, {"refused.pck": data[:at] + b"X" + data[at + 1:]})
    pck = adapter_godot.Pck(os.path.join(base, "refused.pck"))
    check("a damaged file inside a good package: only that file is refused",
          pck.read_file("file3.txt") == files["file3.txt"]
          and "is damaged" in (error(pck.read_file, "file4.txt") or ""))

    # which package: none, others' files, the game's one that can't be read
    plain = write(os.path.join(base, "none"), {"tool.exe": executable(), "sounds.pck": b"AKPK" + b"\0" * 90})
    check("no Godot package (an ordinary executable, Wwise sounds): None", adapter_godot.find_pck(plain) is None)
    leftover = write(os.path.join(base, "leftover"), {"old.pck": old, "drill.exe": executable(),
                                                      "drill.pck": package(files, (4, 6, 3))})
    check("the game's package wins over an unreadable one left there",
          adapter_godot.find_pck(leftover).version() == "4.6.3")
    locked = write(os.path.join(base, "locked"), {"a.pck": good, "drill.exe": executable(),
                                                  "drill.pck": package(files, pack_flags=1)})
    check("the game's package can't be read: the reason, not another package",
          "encrypted" in (error(adapter_godot.find_pck, locked) or ""))
    inside = write(os.path.join(base, "inside"), {"Drill v1/drill.pck": good, "readme.txt": b"x"})
    check("package in a subfolder of the chosen one", adapter_godot.find_pck(inside).version() == "4.5.0")


def check_tables(base):
    messages = {("", "PLAY"): (Name("Play"),), ("menu", "PLAY"): (Name("Start"),),
                ("", "COIN"): (Name("%d coin"), Name("%d coins"))}
    new = resource("Translation", {"locale": "pt_BR", "messages": messages, "plural_rules_override": ""})
    check("Translation of 4.6 and later: contexts and all the plural forms",
          adapter_godot.table_texts(new) == ("pt_BR", ["Play", "Start", "%d coin", "%d coins"]))
    check("Translation up to 4.5, with a script class and external resources before it",
          adapter_godot.table_texts(resource("Translation", {"messages": {Name("PLAY"): Name("Play")}},
                                             script_class="MyTable", external=["res://a.gd", "res://b.gd"]))
          == ("en", ["Play"]))
    forms = [["Play"], ["%d coin", "%d coins"], ["Perch\u00e9?"]]
    texts = [t for m in forms for t in m]
    check("OptimizedTranslation after 4.8: plural forms and offset_table",
          adapter_godot.table_texts(optimized_new(forms)) == ("en", texts))
    check("compressed resource (deflate)",
          adapter_godot.table_texts(optimized_new(forms, compressed=1)) == ("en", texts))
    compressed = optimized_new(forms, compressed=2)
    if zstd:
        check("compressed resource (Zstandard)", adapter_godot.table_texts(compressed) == ("en", texts))
        damaged = compressed.replace(b"\x28\xb5\x2f\xfd", b"\0\0\0\0")
        check("damaged compressed resource (Zstandard): refused",
              "damaged" in (error(adapter_godot.table_texts, damaged) or ""))
    else:
        check("compressed resource (Zstandard) with a Python that can't read it: refused, not taken as empty",
              "Python 3.14" in (error(adapter_godot.table_texts, compressed) or ""))
    check("compression not known", "doesn't know" in (
        error(adapter_godot.table_texts, optimized_new(forms, compressed=4)) or ""))
    future = resource("OptimizedTranslation", {"version": 2, "hash_table": [0], "bucket_table": [0, 0], "strings": b""})
    check("version of the tables not known: refused", "too new" in (error(adapter_godot.table_texts, future) or ""))
    whole = optimized(["Play", "Quit"])
    cut = [error(adapter_godot.table_texts, whole[:n]) for n in range(0, len(whole) - 1, 7)]
    check("table cut at any point: refused", all(cut))

    # several CSV files: several tables for each language; those of an add-on only if the project loads them
    loaded = {"internationalization/locale/translations": ["res://addons/used/b.en.translation"]}
    files = {"project.binary": settings(loaded),
             "text/ui.en.translation": optimized(["Play"]), "text/story.en.translation": optimized(["Once", "Play"]),
             "text/ui.zh_Hans_CN.translation": optimized(["X"]), "addons/tool/a.en.translation": optimized(["Tool"]),
             "addons/used/b.en.translation": optimized(["Used"]), ".godot/x.en.translation": b"",
             "text/story.po": b"", "addons/tool/readme.po": b"",
             "tools/it.po": b'msgid ""\nmsgstr "Language: it\\n"\n\nmsgid "Play"\nmsgstr "Gioca"\n'}  # (not loaded)
    write(base, {"tables.pck": package(files, (4, 6, 3))})
    pck = adapter_godot.Pck(os.path.join(base, "tables.pck"))
    found = adapter_godot.tables(pck)
    check("several tables for each language (%s)" % found, found == {
        "en": ["addons/used/b.en.translation", "text/story.en.translation", "text/ui.en.translation"],
        "zh-Hans-CN": ["text/ui.zh_Hans_CN.translation"]}
        and adapter_godot.texts_of(pck, found["en"]) == ["Used", "Once", "Play"])


def check_script():
    script = adapter_godot.SCRIPT_GD
    code = "\n".join(line.split("#")[0] for line in script.split("\n"))
    check("script for the game: no typed loop variables (only from 4.2), no lambdas or static variables, tabs only",
          not re.search(r"\bfor \w+\s*:", code) and "static var" not in code and "func(" not in code
          and not re.search(r"^ ", script, re.M))
    # a text that is not in the original tables: empty, so that Godot goes on to the other tables and to its fallback
    check("script for the game: a missing text is not answered with its key",
          'StringName(source)' in code and "source = String(key)" not in code)
    check("script for the game: every table of the language is replaced",
          "originals.append(original)" in code and "TranslationServer.remove_translation(original)" in code)


def check_reasons(base):
    """What the player reads when the texts inside the game can't be translated; no file is written."""
    table = {"text/ui.en.translation": optimized(["Play the game", "Quit"])}
    plain = {"project.binary": settings({"application/config/name": "Drill"}), "main.tscn": b"[gd_scene]" * 9}
    off = {"project.binary": settings({"application/config/disable_project_settings_override": True})}
    damaged = {"text/ui.en.translation": optimized(["Play"])[:-9]}
    for name, data, words in (
            ("no texts", package(plain, (4, 2, 2)), "haven't found any texts to translate"),
            ("encrypted", package(dict(plain, **table), pack_flags=1), "does not bypass developer protections"),
            ("Godot 2", b"GDPC" + struct.pack("<4I", 1, 2, 1, 5) + b"\0" * 80, "made with Godot 2"),
            ("wrong contents", package(dict(plain, **table), (4, 2, 2), base_error=-16), "not where its list says"),
            ("damaged table", package(dict(plain, **damaged)), "text/ui.en.translation: it is incomplete or damaged"),
            ("override.cfg turned off", package(dict(off, **table), (4, 6, 3)), "turned off the settings file"),
            ("other languages only", package({"text/ui.de.translation": optimized(["Spielen"], local="de")}),
             "has no table of texts in the original language")):
        folder = write(os.path.join(base, name.replace(".", "")), {"drill.exe": executable(), "drill.pck": data})
        before, lines = fingerprints(folder), []
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
        said = outcome["outcome"].reason
        check("%s: the player reads why (%s)" % (name, said),
              path is None and not completed and outcome["outcome"].code == "NOT_SUPPORTED" and words in said
              and "Unity" not in said and fingerprints(folder) == before)


def check_update(base):
    """A game with several tables, made by an older profile, then updated."""
    files = {"project.binary": settings({}), "text/a.en.translation": optimized(["Play", "Quit"]),
             "text/b.en.translation": optimized(["Once upon a time"])}
    folder = write(os.path.join(base, "Several"), {"drill.exe": executable(), "drill.pck": package(files, (4, 2, 2))})
    lines = []
    path, completed, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)

    def translated():
        with open(os.path.join(folder, adapter_godot.DICTIONARY), encoding="utf-8") as f:
            return sorted(json.load(f)["texts"])

    check("separate package of 4.2 with two tables: the texts of both", completed and
          translated() == ["Once upon a time", "Play", "Quit"])
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    entry = profile["godot"]
    entry["table"] = entry.pop("tables")[0]  # as version 0.2.3 wrote it
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f)
    automatic.reapply(folder, lines.append, test=True, outcome={})
    check("Reapply with a profile of version 0.2.3: the texts of both tables",
          translated() == ["Once upon a time", "Play", "Quit"])
    # an update that puts the package inside the executable: Reapply finds it there
    os.remove(os.path.join(folder, "drill.pck"))
    write(folder, {"drill.exe": package(dict(files, **{"text/b.en.translation": optimized(["Play"])}), (4, 6, 3),
                                        executable())})
    automatic.reapply(folder, lines.append, test=True, outcome={})
    check("package moved into the executable by an update: Reapply finds it", translated() == ["Play", "Quit"])
    write(folder, {"drill.exe": executable(), "drill.pck": package(files, (4, 2, 2))})
    automatic.reapply(folder, lines.append, test=True, outcome={})
    before = fingerprints(folder)
    write(folder, {"drill.pck": package(files, (4, 4, 1), pack_flags=1)})
    said = error(automatic.reapply, folder, lines.append, True)
    after = fingerprints(folder)
    check("game updated with a package that can't be read: Reapply says so and writes nothing (%s)" % said,
          said and "encrypted" in said and {n: h for n, h in after.items() if n != "drill.pck"}
          == {n: h for n, h in before.items() if n != "drill.pck"})


def check_interrupted(base):
    """The installation stops at any point (a locked file, the PC turned off): Restore originals and a second
    installation find the game's files as they were."""
    texts, silent = {"Upgrade": "Migliora"}, lambda *a: None
    real = adapter_godot.write_atomic
    for own in (None, "[display]\nwindow/size/mode=3\n"):
        wrong = []
        for step in range(5):
            for again in (False, True):
                folder = os.path.join(base, "%s-%d-%d" % ("own" if own else "none", step, again))
                game(folder, override=own)
                before, left = fingerprints(folder), [step]

                def write_until(path, data):
                    if not left[0]:
                        raise PermissionError("locked")
                    left[0] -= 1
                    real(path, data)

                adapter_godot.write_atomic = write_until
                try:
                    adapter_godot.install(folder, "en", texts, "it", silent)
                except PermissionError:
                    pass
                finally:
                    adapter_godot.write_atomic = real
                if again:
                    adapter_godot.install(folder, "en", texts, "it", silent)
                adapter_godot.uninstall(folder, silent)
                if fingerprints(folder) != before:
                    wrong.append((step, again))
        check("installation stopped halfway (%s), then restored or repeated: folder identical (%s)" % (
            "with the game's override.cfg" if own else "no override.cfg of the game", wrong or "every point"),
            not wrong)

    folder = os.path.join(base, "read-only")
    game(folder, override="[display]\nwindow/size/mode=3\n")
    before = fingerprints(folder)
    for n in before:
        os.chmod(os.path.join(folder, n), stat.S_IREAD)
    adapter_godot.install(folder, "en", texts, "it", silent)
    adapter_godot.uninstall(folder, silent)
    check("a game with every file marked as read-only, its override.cfg too: restored, and still read-only",
          fingerprints(folder) == before and not any(
              os.stat(os.path.join(folder, n)).st_mode & stat.S_IWRITE for n in before))
    for n in before:
        os.chmod(os.path.join(folder, n), stat.S_IREAD | stat.S_IWRITE)

    # an update of the game brings its own new override.cfg: PatchSmith's old copy must not take its place
    override = os.path.join(base, "own-new", "override.cfg")
    game(os.path.dirname(override), override="[a]\nx=1\n")
    for again in (True, False):
        adapter_godot.install(os.path.dirname(override), "en", texts, "it", silent)
        with open(override, "w", encoding="utf-8", newline="") as f:
            f.write("[a]\nx=2\n")
        if again:
            adapter_godot.install(os.path.dirname(override), "en", texts, "it", silent)
        adapter_godot.uninstall(os.path.dirname(override), silent)
        with open(override, encoding="utf-8", newline="") as f:
            text = f.read()
        check("new override.cfg from an update of the game, %s: kept" % ("Reapply, Restore" if again else "Restore"),
              text == "[a]\nx=2\n")
    # changed by hand: the player's lines stay, PatchSmith's one (to a script that is no longer there) does not
    os.remove(override)
    adapter_godot.install(os.path.dirname(override), "en", texts, "it", silent)
    with open(override, "a", encoding="utf-8", newline="") as f:
        f.write("[display]\nwindow/size/mode=3\n")
    adapter_godot.uninstall(os.path.dirname(override), silent)
    with open(override, encoding="utf-8", newline="") as f:
        text = f.read()
    check("override.cfg changed by hand: after Restore only the player's lines are left",
          "mode=3" in text and "Patchsmith" not in text)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")

    check_packages(os.path.join(base, "packages"))
    check_refusals(os.path.join(base, "refusals"))
    check_tables(os.path.join(base, "tables"))
    check_script()
    check_reasons(os.path.join(base, "reasons"))
    check_update(os.path.join(base, "update"))
    check_interrupted(os.path.join(base, "interrupted"))

    # reading
    folder = os.path.join(base, "Drill")
    game(folder)
    pck = adapter_godot.Pck(os.path.join(folder, "drill.exe"))
    tables = adapter_godot.tables(pck)
    en = adapter_godot.table_texts(pck.read_file(tables["en"][0]))
    de = adapter_godot.table_texts(pck.read_file(tables["de"][0]))
    check("embedded PCK, tables per language; OptimizedTranslation (smaz too) and Translation read (%s, %s)"
              % (ascii(en), ascii(de)), pck.version() == "4.4.1" and sorted(tables) == ["de", "en"]
              and en == ("en", ["the drill is ready", "Upgrade", "Unlock [color=40ff40]overdrive[/color] mode"])
              and de[0] == "de" and sorted(de[1]) == ["Der Bohrer ist bereit", "Verbessern"])

    # full flow with the fake translator
    before = fingerprints(folder)
    lines = []
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    profile = json.load(open(path, encoding="utf-8")) if path else {}
    with open(os.path.join(folder, "override.cfg"), encoding="utf-8") as f:
        override = f.read()
    with open(os.path.join(folder, adapter_godot.DICTIONARY), encoding="utf-8") as f:
        dictionary = json.load(f)
    check("Analyze and translate: godot profile, override.cfg with the autoload, script and translations next "
              "to the executable",
              completed and profile.get("engine") == "godot" and outcome["outcome"].code == "OK"
              and '[autoload]' in override and 'PatchsmithTraduzione="*res://patchsmith-traduzione.gd"' in override
              and os.path.exists(os.path.join(folder, adapter_godot.SCRIPT))
              and dictionary["language"] == "en" and dictionary["additions"] == ["it"]
              and dictionary["texts"].get("Upgrade", "").startswith("[it]")
              and "[color=40ff40]" in dictionary["texts"].get("Unlock [color=40ff40]overdrive[/color] mode", ""))
    with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
        script = f.read()
    leaving = script.partition("func _exit_tree()")[2].partition("\nfunc ")[0]
    # (seen with the real engine 4.2.2: a translation made by a script and still there at the end crashes it)
    check("the script takes its translations away when the game closes",
          script.count("add_translation(bridge)") == script.count("_bridges.append(bridge)") == 1
          and "for bridge in _bridges:" in leaving and "remove_translation(bridge)" in leaving)
    check("the game's package has not changed", fingerprints(folder)["drill.exe"] == before["drill.exe"])
    automatic.reapply(folder, lines.append, test=True, outcome={})
    automatic.restore(folder, lines.append, outcome={})
    check("Reapply and then Restore originals: folder identical to before", fingerprints(folder) == before)

    # the game's own override.cfg: kept and put back
    another = os.path.join(base, "DrillWithOverride")
    game(another, override="[display]\nwindow/size/mode=3\n")
    before = fingerprints(another)
    automatic.analyze_and_translate(another, "auto", "it", "fake", lines.append)
    with open(os.path.join(another, "override.cfg"), encoding="utf-8") as f:
        merged = f.read()
    automatic.restore(another, lines.append, outcome={})
    check("the game's override.cfg: its settings stay, then put back identical",
              "window/size/mode=3" in merged and "PatchsmithTraduzione" in merged and fingerprints(another) == before)

    # Italian already in the game
    ita = os.path.join(base, "DrillItalian")
    game(ita, with_italian=True)
    before = fingerprints(ita)
    path, completed, outcome = automatic.analyze_and_translate(ita, "auto", "it", "fake", lines.append)
    check("Italian table already in the game: official language, no file written",
              not completed and outcome["outcome"].code == "OFFICIAL" and fingerprints(ita) == before)

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
