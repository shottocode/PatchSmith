"""Packed web games (see patchsmith/archive.py): Electron's app.asar, NW.js's package.nw and the zip after its program.
Everything is fake and written here: archives with the fingerprints of the files, files kept out of the archive, the
switches of the Electron program, a program with a signature. Every other file must stay the same and "Restore
originals" must give back the original archive, byte for byte.

Usage: python -I test/test_web_archive.py <test_folder_that_does_not_exist>
"""
import hashlib
import io
import json
import os
import random
import stat
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import archive, auto as automatic, checks, detection, outcome as outcomes, project  # noqa: E402
import fake_web_game  # noqa: E402

OUTCOMES = []
TMP = ".patchsmith-tmp"


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def write(folder, files):
    for name, data in files.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def read(*parts):
    with open(os.path.join(*parts), "rb") as f:
        return f.read()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprints(folder):
    output = {}
    for root, _, files in os.walk(folder):
        for n in files:
            output[os.path.relpath(os.path.join(root, n), folder).replace(os.sep, "/")] = sha(read(root, n))
    return output


# --- the fake archives -----------------------------------------------------------------------------------------------

BLOCK = 4 * 1024 * 1024


def integrity(data):
    return {"algorithm": "SHA256", "hash": sha(data), "blockSize": BLOCK,
            "blocks": [sha(data[i:i + BLOCK]) for i in range(0, max(1, len(data)), BLOCK)]}


def asar(files, checked=True, unpacked=(), **extra):
    """An Electron archive as electron-packager writes it: the files one after the other, with their fingerprints.
    unpacked: the names of the files kept in app.asar.unpacked. extra: nodes of the index to add."""
    tree, blob = {"files": {}}, b""
    for name, data in files.items():
        *folders, last = name.split("/")
        node = tree
        for x in folders:
            node = node["files"].setdefault(x, {"files": {}})
        entry = node["files"][last] = {"size": len(data)}
        if name in unpacked:
            entry["unpacked"] = True
        else:
            entry["offset"] = str(len(blob))
            blob += data
        if checked:
            entry["integrity"] = integrity(data)
    tree["files"].update(extra)
    head = json.dumps(tree, separators=(",", ":")).encode()
    pad = -len(head) % 4
    return struct.pack("<4I", 4, len(head) + pad + 8, len(head) + pad + 4, len(head)) + head + bytes(pad) + blob


def asar_files(data):
    """{name: content} of an archive, read without PatchSmith's code; the fingerprints are checked."""
    _, length, _, letters = struct.unpack("<4I", data[:16])
    found = {}

    def visit(node, prefix):
        for name, child in node["files"].items():
            if "files" in child:
                visit(child, prefix + name + "/")
            elif child.get("unpacked"):
                found[prefix + name] = ("out", child["size"], child.get("integrity"))
            else:
                start = 8 + length + int(child["offset"])
                content = data[start:start + child["size"]]
                if len(content) != child["size"] or child.get("integrity", integrity(content)) != integrity(content):
                    raise AssertionError("wrong place or fingerprint: " + prefix + name)
                found[prefix + name] = content
    visit(json.loads(data[16:16 + letters]), "")
    return found


def zipped(files, stored=(), password=False):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data, zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED)
        z.comment = b"made by a packer"
    data = out.getvalue()
    if password:  # the flag of the encrypted files
        p = data.index(b"PK\1\2")
        data = data[:p + 8] + b"\1\0" + data[p + 10:]
    return data


def program(signature=0, fuses=None):
    """A program (PE, 64 bits) with or without a digital signature, and with Electron's list of switches."""
    optional = struct.pack("<H", 0x20b) + bytes(106) + struct.pack("<I", 16) + bytes(32) + struct.pack(
        "<II", 4096 if signature else 0, signature) + bytes(88)
    data = b"MZ" + bytes(58) + struct.pack("<I", 128) + bytes(64) + b"PE\0\0" + bytes(20) + optional + bytes(900)
    if fuses is not None:
        data += archive.FUSES + bytes([1, len(fuses)]) + fuses
    return data + bytes(300)


ELECTRON = {"chrome_100_percent.pak": b"pak", "v8_context_snapshot.bin": b"v8",
            "Game.exe": program(fuses=b"101100")}
NWJS = {"nw.dll": b"MZ", "nw_100_percent.pak": b"pak", "Game.exe": program()}
TEXTS = json.dumps(fake_web_game.TEXTS, indent=1).encode()
IMAGE = random.Random(7).randbytes(300_000)
WEB = {"assets/a.png": IMAGE[:5000], "assets/empty.txt": b"", "data/texts.json": TEXTS,
       "game.js": fake_web_game.CODE.encode(), "img/lantern.png": IMAGE, "index.html": fake_web_game.PAGE.encode(),
       "main.js": b"const {app} = require('electron')", "node_modules/lib/data.json": TEXTS,
       "package.json": b'{"name": "lantern", "main": "main.js"}'}
LINES = ["Good evening, traveller. The harbor is closed tonight.", "The lighthouse went dark an hour ago.",
         "Take this lamp and follow the stairs.", "Nobody has seen the keeper since the storm.",
         "I heard a voice near the old pier.", "Come back when you have found the missing key."]


def rpgmaker_files():
    """A small game made with RPG Maker MZ."""
    def event(lines):
        commands = [{"code": 101, "indent": 0, "parameters": ["Actor1", 0, 0, 2, "Marlo"]}]
        commands += [{"code": 401, "indent": 0, "parameters": [t]} for t in lines]
        return commands + [{"code": 0, "indent": 0, "parameters": []}]
    game_map = {"displayName": "Old Harbor", "note": "", "events": [None] + [
        {"id": i + 1, "name": "EV%03d" % (i + 1), "note": "", "pages": [{"list": event([t])}]}
        for i, t in enumerate(LINES)]}
    system = {"gameTitle": "Harbor", "currencyUnit": "G", "terms": {
        "basic": ["Level", "Lv"], "commands": ["Fight", "Escape"], "params": ["Max HP"], "messages": {}},
        "elements": [""], "skillTypes": [""], "weaponTypes": [""], "armorTypes": [""], "equipTypes": [""]}
    items = [None, {"id": 1, "name": "Healing Potion", "description": "Restores a little health.", "note": ""}]
    empty = {n: b"[null]" for n in ("Actors", "Classes", "Skills", "Weapons", "Armors", "Enemies", "Troops", "States",
                                    "CommonEvents")}
    return {"package.json": b'{"name": "harbor", "main": "index.html"}', "index.html": b"<html><head></head></html>",
            "js/rmmz_core.js": b"// rmmz_core.js", "js/plugins.js": b"var $plugins = [];",
            "img/system/Window.png": IMAGE,
            **{"data/%s.json" % n: d for n, d in empty.items()}, "data/System.json": json.dumps(system).encode(),
            "data/Items.json": json.dumps(items).encode(), "data/Map001.json": json.dumps(game_map).encode()}


def translate(folder, dest="it", **options):
    lines = []
    path, completed, d = automatic.analyze_and_translate(folder, "auto", dest, "fake", lines.append, **options)
    return d["outcome"], path, "\n".join(lines)


def restored(folder, before):
    automatic.restore(folder, lambda _m: None)
    return fingerprints(folder) == before


# --- the tests -------------------------------------------------------------------------------------------------------

def test_module(base):
    """archive.py on its own: what is written, read without its code."""
    folder = os.path.join(base, "module")
    big = random.Random(3).randbytes(BLOCK + 10)  # two blocks of fingerprints
    files = {**WEB, "big.bin": big}
    for name, checked in (("checked", True), ("plain", False)):
        path = os.path.join(folder, name, "app.asar")
        data = asar(files, checked)
        write(os.path.dirname(path), {"app.asar": data})
        new = {"data/texts.json": TEXTS * 40, "big.bin": big[::-1] + b"more", "assets/empty.txt": "è".encode()}
        added = dict(new, **{"data/new file.js": b"// new"})
        archive.Archive(path).write(added)
        after = asar_files(read(path))
        check("asar %s: the changed and new files are in it, every other one is identical (fingerprints too)" % name,
              after == {**files, **added})
        first = archive.Archive(path)
        check("...and the original contents can still be read (%s)" % name,
              first.state == "ours" and {n: first.read(n) for n in first.files} == files)
        check("...writing the same again does nothing", first.write(added) is False)
        first.write({"game.js": b"x"})
        check("...writing others starts again from the original", asar_files(read(path)) == {**files, "game.js": b"x"})
        size = os.path.getsize(path + project.BACKUP_SUFFIX)
        ok = project.restore_file(path, lambda _m: None)
        check("...the backup is only the index (%d bytes) and the archive goes back identical" % size,
              ok and size < 8000 and read(path) == data and os.listdir(os.path.dirname(path)) == ["app.asar"])

    # hundreds of files: the longer index covers the first ones, which move
    many = {"f/%03d.txt" % i: b"%d" % i * (i % 7) for i in range(400)}
    many["f/zero.json"] = b"{}"
    data = asar(many)
    write(folder, {"many/app.asar": data})
    path = os.path.join(folder, "many", "app.asar")
    changes = {"f/%03d.txt" % i: b"translated %d" % i for i in range(0, 400, 2)}
    archive.Archive(path).write(changes)
    check("asar with a longer index: the files under it are moved", asar_files(read(path)) == {**many, **changes}
          and read(path)[:16] != data[:16])
    # a restore interrupted between the index and the end can be repeated
    with open(path, "r+b") as f:
        f.write(read(path + project.BACKUP_SUFFIX))
    check("interrupted restore: repeated", project.restore_file(path, lambda _m: None) and read(path) == data)

    for name, start in (("package.nw", b""), ("Game.exe", program())):
        data = start + zipped({**files, "così/è.json": b"{}"}, stored=("game.js", "img/lantern.png"))
        write(folder, {"zip/" + name: data})
        path = os.path.join(folder, "zip", name)
        added = {"data/texts.json": TEXTS * 40, "game.js": b"// stored", "così/è.json": b'{"a": 1}',
                 "nuovo è.js": b"// new"}
        archive.Archive(path).write(added)
        with zipfile.ZipFile(path) as z:
            after = {n: z.read(n) for n in z.namelist()}
            same = z.testzip() is None and z.comment == b"made by a packer"
        new = read(path)
        check("%s: rewritten zip, opened by another program" % name,
              same and after == {**files, **added} and new.startswith(data))
        original = archive.Archive(path)
        check("...original contents still readable, and restored identical",
              original.read("game.js") == files["game.js"] and project.restore_file(path, lambda _m: None)
              and read(path) == data)


def test_games(base):
    """The whole procedure on packed games: menus and JSON data, RPG Maker, with every kind of archive."""
    rpg = rpgmaker_files()
    games = {
        "asar": ({**ELECTRON, "resources/app.asar": asar(WEB)}, "resources/app.asar", asar_files),
        "asar-plain": ({**ELECTRON, "resources/app.asar": asar(WEB, False)}, "resources/app.asar", asar_files),
        "nw": ({**NWJS, "package.nw": zipped(WEB)}, "package.nw", None),
        "nw-exe": ({**NWJS, "Game.exe": program() + zipped(WEB)}, "Game.exe", None),
        "asar-launcher": ({**ELECTRON, "launcher/tips.json": TEXTS, "resources/app.asar": asar(WEB)},
                          "resources/app.asar", asar_files),
    }

    def content(data, reader):
        if reader:
            return reader(data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return {n: z.read(n) for n in z.namelist()}

    for name, (files, container, reader) in games.items():
        folder = os.path.join(base, name, "Game " + name)
        write(folder, files)
        before = fingerprints(folder)
        e, path, log = translate(folder)
        after = fingerprints(folder)
        inside = content(read(folder, *container.split("/")), reader)
        changed = {n for n in inside if inside[n] != WEB.get(n)}
        texts = json.loads(inside["data/texts.json"])
        check("%s: translated, only the texts and the page change inside the archive (%s)" % (name, sorted(changed)),
              e.code == "OK" and e.written and changed == {"data/texts.json", "index.html", "patchsmith-traduzione.js"}
              and texts["dialogues"][0]["text"] != fake_web_game.TEXTS["dialogues"][0]["text"]
              and texts["dialogues"][0]["id"] == 1 and set(WEB) <= set(inside))
        loose = {n for n in before if after[n] != before[n]}
        check("...outside it only the launcher's texts, and nothing is left over",
              loose == {container} | ({"launcher/tips.json"} if "launcher" in name else set())
              and not any(TMP in n for n in after))
        d = {}
        automatic.reapply(folder, lambda _m: None, test=True, outcome=d)
        check("...'Reapply' leaves the same archive", d["outcome"].code == "OK" and
              fingerprints(folder)[container] == after[container])
        e, _, _ = translate(folder)
        check("...a second 'Analyze and translate' too", e.code == "OK"
              and fingerprints(folder)[container] == after[container])
        check("...'Restore originals' gives everything back, byte for byte", restored(folder, before))

    for name, files, container, reader in (
            ("rpg-nw", {**NWJS, "package.nw": zipped(rpg)}, "package.nw", None),
            ("rpg-asar", {**ELECTRON, "resources/app.asar": asar({"www/" + n: d for n, d in rpg.items()})},
             "resources/app.asar", asar_files),
            ("rpg-exe", {**NWJS, "Game.exe": program() + zipped(rpg)}, "Game.exe", None)):
        folder = os.path.join(base, name, "Harbor " + name)
        write(folder, files)
        before = fingerprints(folder)
        e, path, log = translate(folder)
        profile = automatic._read_profile(path) if path else {}
        inside = {n[4:] if n.startswith("www/") else n: d for n, d in
                  content(read(folder, *container.split("/")), reader).items()}
        changed = {n for n in inside if inside[n] != rpg[n]}
        check("%s: RPG Maker's own procedure inside the archive (%s)" % (name, sorted(changed)),
              e.code == "OK" and profile.get("engine") == "rpgmaker" and "data/Map001.json" in changed
              and all(n.startswith("data/") for n in changed)
              and all("!/" in v["path"] for v in profile["file"]))
        check("...restored", restored(folder, before))

    os.chmod(os.path.join(folder, container), stat.S_IREAD)
    e, _, _ = translate(folder)
    changed = fingerprints(folder)[container] != before[container]
    check("read-only archive: translated and restored all the same, and still read-only",
          e.code == "OK" and changed and restored(folder, before)
          and not os.stat(os.path.join(folder, container)).st_mode & stat.S_IWRITE)
    os.chmod(os.path.join(folder, container), stat.S_IREAD | stat.S_IWRITE)


def test_beside(base):
    """Files that Electron keeps out of the archive, in app.asar.unpacked: the index holds their size."""
    folder = os.path.join(base, "unpacked", "Game")
    data = asar(WEB, unpacked=("data/texts.json", "game.js"))
    write(folder, {**ELECTRON, "resources/app.asar": data,
                   **{"resources/app.asar.unpacked/" + n: WEB[n] for n in ("data/texts.json", "game.js")}})
    before = fingerprints(folder)
    e, _, _ = translate(folder)
    texts = read(folder, "resources", "app.asar.unpacked", "data", "texts.json")
    inside = asar_files(read(folder, "resources", "app.asar"))
    check("file in app.asar.unpacked: translated where it is, with its new size in the index",
          e.code == "OK" and texts != TEXTS and inside["data/texts.json"] == ("out", len(texts), integrity(texts))
          and inside["game.js"] == ("out", len(WEB["game.js"]), integrity(WEB["game.js"])))
    e, _, _ = translate(folder)
    check("...a second time", e.code == "OK" and read(folder, "resources", "app.asar.unpacked", "data",
                                                      "texts.json") == texts)
    check("...restored", restored(folder, before))


def test_refused(base):
    """Protections and damaged archives: nothing is touched and the reason is said."""
    broken = asar(WEB)
    games = {
        "checked-by-electron": ({**ELECTRON, "Game.exe": program(fuses=b"101110"), "resources/app.asar": asar(WEB)},
                                "It is a protection"),
        "checked-by-nwjs": ({**NWJS, "package.nw": zipped({**WEB, "_metadata/verified_contents.json": b"[]"})},
                            "It is a protection"),
        "signed-program": ({**NWJS, "Game.exe": program(signature=800) + zipped(WEB)}, "digital signature"),
        "encrypted-zip": ({**NWJS, "package.nw": zipped(WEB, password=True)}, "encrypted"),
        "not-an-archive": ({**ELECTRON, "resources/app.asar": random.Random(1).randbytes(4096)}, "cannot be read"),
        "cut": ({**ELECTRON, "resources/app.asar": broken[:len(broken) // 2]}, "cannot be read"),
        "impossible-sizes": ({**ELECTRON, "resources/app.asar": asar(WEB, trap={"size": 10 ** 12, "offset": "0"})},
                             "cannot be read"),
        "negative-sizes": ({**ELECTRON, "resources/app.asar": asar(WEB, trap={"size": -5, "offset": "0"})},
                           "cannot be read"),
    }
    for name, (files, words) in games.items():
        folder = os.path.join(base, name, "Game " + name)
        write(folder, files)
        before = fingerprints(folder)
        e, path, _ = translate(folder)
        window = outcomes.window(e)["text"]
        check("%s: refused with the reason, nothing touched" % name, e.code == "NOT_SUPPORTED" and words in window
              and path is None and not e.written and fingerprints(folder) == before)
    ok = {**ELECTRON, "Game.exe": program(signature=800, fuses=b"101100"), "resources/app.asar": asar(WEB)}
    folder = os.path.join(base, "signed-electron", "Game")
    write(folder, ok)
    check("an Electron program with a signature does not matter: the archive is another file",
          detection.detect(folder)["packed_refusal"] is None)


def test_updates(base):
    """An update of the game replaces the archive; the check after playing; no space; the archive in use."""
    folder = os.path.join(base, "update", "Game")
    write(folder, {**ELECTRON, "resources/app.asar": asar(WEB)})
    e, path, _ = translate(folder)
    app = os.path.join(folder, "resources", "app.asar")
    found = checks.check(path, apply=False, log=None, events=[])
    check("check of a translated packed game: no problems (%s)" % [p.code for p in found], not found)
    check("...and it has signals to know when to look again", "resources/app.asar" in checks.signals(path))
    changed = json.loads(TEXTS)
    changed["dialogues"].append({"id": 13, "text": "A new lighthouse has been built on the cliff."})
    new = asar({**WEB, "data/texts.json": json.dumps(changed).encode()})
    write(folder, {"resources/app.asar": new})
    codes = [p.code for p in checks.check(path, apply=False, log=None, events=[])]
    check("the archive of an update: seen by the check (%s)" % codes, "UPDATED" in codes)
    before = len(json.load(open(project.memory_path(automatic._read_profile(path), True), encoding="utf-8")))
    e, _, log = translate(folder)
    after = len(json.load(open(project.memory_path(automatic._read_profile(path), True), encoding="utf-8")))
    texts = json.loads(asar_files(read(app))["data/texts.json"])
    check("...translated again, only the new text (%d more)" % (after - before), e.code == "OK" and after == before + 1
          and texts["dialogues"][-1]["text"] != changed["dialogues"][-1]["text"] and "new original" in log)
    automatic.restore(folder, lambda _m: None)
    check("...and restored to the new version", read(app) == new)

    # an update with which the game starts checking its archive: "Reapply" does not write into it either
    translate(folder)
    write(folder, {"resources/app.asar": new, "Game.exe": program(fuses=b"101110")})
    d, lines = {}, []
    automatic.reapply(folder, lines.append, test=True, outcome=d)
    check("a protection added by an update: 'Reapply' writes nothing and says why (%s)" % d["outcome"].code,
          read(app) == new and not d["outcome"].written and d["outcome"].code != "OK"
          and any("It is a protection" in x for x in lines))
    write(folder, {"Game.exe": ELECTRON["Game.exe"]})
    automatic.restore(folder, lambda _m: None)

    # the game put its original back (a verification of the files): fixed on its own by the check
    translate(folder)
    written = read(app)
    write(folder, {"resources/app.asar": new})
    codes = [p.code for p in checks.check(path, apply=False, log=None, events=[])]
    automatic.reapply(folder, lambda _m: None, test=True)
    check("the original put back by the game: seen, and 'Reapply' writes the translation again (%s)" % codes,
          "RESTORED_BY_GAME" in codes and read(app) == written)
    automatic.restore(folder, lambda _m: None)

    real = archive.shutil.disk_usage
    archive.shutil.disk_usage = lambda _p: type("Usage", (), {"free": 1000, "total": 1, "used": 1})
    try:
        said = ""
        try:
            translate(folder)
        except RuntimeError as e:
            said = str(e)
    finally:
        archive.shutil.disk_usage = real
    check("no free space: said before writing, nothing touched", "enough free space" in said and read(app) == new
          and sorted(os.listdir(os.path.dirname(app))) == ["app.asar"])

    real = archive.os.replace

    def in_use(a, b):
        if b == app:
            raise PermissionError(13, "in use")
        return real(a, b)
    archive.os.replace = in_use
    try:
        e, _, _ = translate(folder)
    finally:
        archive.os.replace = real
    check("archive in use: the outcome does not say that the game is translated (%s, %d left)" % (e.code, e.remaining),
          e.code == "PERMISSIONS" and "app.asar" in e.reason and not e.written and not e.translated_items
          and not e.remaining and read(app) == new
          and sorted(os.listdir(os.path.dirname(app))) == ["app.asar"])
    e, _, _ = translate(folder)
    check("...and then it works", e.code == "OK" and read(app) == written)
    automatic.restore(folder, lambda _m: None)

    # the disk of the temporary files is full: said, instead of skipping the files that do not fit
    real = archive.os.makedirs

    def full(path, *a, **k):
        if "patchsmith-" in str(path) and "data" in os.path.basename(str(path)):
            raise OSError(28, "No space left on device")
        return real(path, *a, **k)
    archive.os.makedirs = full
    try:
        archive.Workspace(folder, "resources/app.asar")
        failed = False
    except OSError as e:
        failed = e.errno == 28
    finally:
        archive.os.makedirs = real
    check("temporary folder without space: the files are not skipped in silence", failed)


def test_same_size(base):
    """An update that changes a few letters: the archive has the same size, and the asar the same index."""
    for name, container, pack in (("same-asar", "resources/app.asar", lambda files: asar(files, False)),
                                  ("same-nw", "package.nw", lambda files: zipped(files, stored=files))):
        folder = os.path.join(base, name, "Game")
        write(folder, {**(ELECTRON if container.endswith("asar") else NWJS), container: pack(WEB)})
        translate(folder)
        new = pack({**WEB, "main.js": WEB["main.js"].replace(b"const", b"let  ")})
        write(folder, {container: new})
        said = ""
        try:
            e, _, _ = translate(folder)
            said = e.code
        except RuntimeError as error:
            said = str(error)
        check("%s: an update of the same size is translated again (%s)" % (name, said),
              said == "OK" and read(folder, *container.split("/")) != new)
        automatic.restore(folder, lambda _m: None)
        check("...and restored to the new version", read(folder, *container.split("/")) == new)


def test_closed(base):
    """PatchSmith or the PC closed between two steps: "Restore originals" leaves only the game."""
    folder = os.path.join(base, "closed", "Game")
    write(folder, {**ELECTRON, "resources/app.asar": asar(WEB)})
    before, app = fingerprints(folder), "resources/app.asar"
    data = read(folder, app)
    write(folder, {app + TMP: data, app + project.BACKUP_SUFFIX: data[:500]})
    check("closed while writing the new archive: its copy does not stay in the game", restored(folder, before))
    write(folder, {app + project.BACKUP_SUFFIX: b"something else"})
    automatic.restore(folder, lambda _m: None)
    check("...a backup that is not the beginning of the archive is not removed", fingerprints(folder) != before)
    os.remove(os.path.join(folder, *app.split("/")) + project.BACKUP_SUFFIX)
    translate(folder)
    real, removed = archive.os.remove, []

    def stops(path):
        if str(path).endswith(project.INFO_SUFFIX):
            removed.append(path)
            raise KeyboardInterrupt
        real(path)
    archive.os.remove = stops
    try:
        automatic.restore(folder, lambda _m: None)
    except KeyboardInterrupt:
        pass
    finally:
        archive.os.remove = real
    check("closed at the end of a restore: repeated, it finishes", len(removed) == 1 and restored(folder, before))


def test_not_the_game(base):
    """An index.html that is not the game: the documentation or a part of a game made with something else."""
    def pages(name, *paths):
        folder = os.path.join(base, "pages", name)
        for p in paths:
            os.makedirs(os.path.dirname(os.path.join(folder, *p.split("/"))), exist_ok=True)
            with open(os.path.join(folder, *p.split("/")), "wb") as f:
                f.write(b"<html><body><h1>Welcome to the page</h1></body></html>" if p.endswith(".html") else b"MZ")
        outcome = detection.detect(folder)
        return outcome["web_roots"], any(r["name"] == "Web" for r in outcome["results"])
    nothing = ([], False)
    check("the documentation for mods is not the game (The Binding of Isaac: tools/LuaDocs), nor is a manual",
          pages("isaac", "isaac-ng.exe", "Lua5.3.3r.dll", "tools/LuaDocs/index.html", "tools/ModUploader/up.exe")
          == nothing and pages("manual", "game.exe", "Manual/index.html", "docs/en/index.html") == nothing)
    check("pages deep inside a game made with something else: not a web game",
          pages("native", "bin/game.exe", "bin/data/gui/hud/index.html") == nothing)
    check("a web game: next to its program, one folder below, with Chromium's files also deeper, or without a program",
          [pages("plain", "game.exe", "index.html")[1], pages("www", "game.exe", "www/index.html")[1],
           pages("cef", "game.exe", "libcef.dll", "data/html/index.html")[1], pages("alone", "a/b/index.html")[1]]
          == [True] * 4)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    for test in (test_module, test_games, test_beside, test_refused, test_updates, test_same_size, test_closed,
                 test_not_the_game):
        test(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
