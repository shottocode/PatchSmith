"""The games installed by the stores (stores.py), for the "Installed games…" window.

Usage: python -I test/test_stores.py <empty_temp_folder>
Fake manifests, registry and folders in the test folder: Epic Games, GOG, Ubisoft Connect, EA app, itch.io and Xbox;
add-ons, engines, tools, unfinished installations, folders that are no longer there and damaged data left out; the
same folder only once, with Steam first; one store that cannot be read does not hide the others.
"""
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import steam, stores  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))
    return path


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)

    def folder(*parts):
        path = os.path.join(base, *parts)
        os.makedirs(path, exist_ok=True)
        return path
    os.environ["ProgramData"], os.environ["APPDATA"] = folder("ProgramData"), folder("Roaming")
    os.environ["SystemDrive"] = folder("disk")
    keys = {}
    real_registry, stores._registry = stores._registry, lambda path: keys.get(path, [])
    stores._fixed_drives = lambda: [folder("disk"), folder("disk2")]
    steam.installed_games = lambda steam=None: None
    check("no store on the PC: no games, no errors", stores.installed_games() == [])

    # Epic Games
    manifests = os.path.join(base, "ProgramData", "Epic", "EpicGamesLauncher", "Data", "Manifests")

    def item(n, name, where, **more):
        write(os.path.join(manifests, "%s.item" % n), dict({
            "DisplayName": name, "InstallLocation": where, "AppName": "app%s" % n, "MainGameAppName": "app%s" % n,
            "AppCategories": ["public", "games", "applications"], "bIsIncompleteInstall": False}, **more))
    item(1, "Zephyr  Islands ", folder("Epic", "Zephyr").replace("\\", "/"))
    item(2, "Zephyr Islands - Season Pass", folder("Epic", "Zephyr"), MainGameAppName="app1")
    item(3, "Unfinished", folder("Epic", "Unfinished"), bIsIncompleteInstall=True)
    item(4, "Unreal Engine", folder("Epic", "UE_5.4"), AppName="UE_5.4", AppCategories=["public", "engines"])
    item(5, "Gone", os.path.join(base, "Epic", "Gone"))
    item(6, "Extra Level", folder("Epic", "Extra"), AppCategories=["public", "games", "addons"])
    item(7, "Wrong types", 12)
    item(8, None, folder("Epic", "Nameless Game"), AppCategories=None)
    item(9, "Relative", "Epic/Zephyr")
    item(10, "A Whole Disk", os.path.splitdrive(base)[0] + "\\")
    write(os.path.join(manifests, "damaged.item"), b'{"DisplayName": "Dam')
    write(os.path.join(manifests, "list.item"), b"[1, 2]")
    write(os.path.join(manifests, "notes.txt"), {"DisplayName": "Not a manifest"})

    def found():
        return [(g["store"], g["name"], os.path.relpath(g["folder"], base)) for g in stores.installed_games()]
    epic = [("Epic Games", "Nameless Game", os.path.join("Epic", "Nameless Game")),
            ("Epic Games", "Zephyr Islands", os.path.join("Epic", "Zephyr"))]
    check("Epic Games: the games and not add-ons, engines, unfinished or missing ones; damaged manifests ignored (%s)"
          % found(), found() == epic)

    # GOG: the registry, and the info files of the games without a key
    keys[r"GOG.com\Games"] = [
        ("101", {"gameID": "101", "gameName": "Old Castle", "path": folder("GOG", "Old Castle"), "dependsOn": ""}),
        ("102", {"gameID": "102", "gameName": "Old Castle: The Crypt", "path": folder("GOG", "Old Castle"),
                 "dependsOn": "101"}),
        ("103", {"GAMENAME": "Capitals", "PATH": folder("GOG", "Capitals")}), ("104", {"gameName": "No folder"}),
        ("105", {"gameName": "Number", "path": 5})]
    write(os.path.join(base, "ProgramData", "GOG.com", "Galaxy", "config.json"), {"libraryPath": folder("Galaxy")})
    write(os.path.join(base, "Galaxy", "River", "goggame-201.info"), {"gameId": "201", "rootGameId": "201",
                                                                     "name": "River Tale"})
    write(os.path.join(base, "Galaxy", "River", "goggame-200.info"), {"gameId": "200", "rootGameId": "201",
                                                                     "name": "River Tale DLC"})
    write(os.path.join(base, "Galaxy", "Only add-on", "goggame-300.info"), {"gameId": "300", "rootGameId": "299",
                                                                           "name": "Alone DLC"})
    write(os.path.join(base, "Galaxy", "Broken", "goggame-400.info"), b"\xff\xfe{")
    write(os.path.join(base, "disk", "GOG Games", "Mill", "goggame-9.info"), {"gameId": "9", "name": "Mill Town"})
    gog = [("GOG", "Capitals", os.path.join("GOG", "Capitals")),
           ("GOG", "Mill Town", os.path.join("disk", "GOG Games", "Mill")),
           ("GOG", "Old Castle", os.path.join("GOG", "Old Castle")),
           ("GOG", "River Tale", os.path.join("Galaxy", "River"))]
    check("GOG: from the registry and from the info files, add-ons left out (%s)" % found(),
          [g for g in found() if g[0] == "GOG"] == gog)

    # Ubisoft Connect and EA app: the registry
    keys[r"Ubisoft\Launcher\Installs"] = [("50", {"InstallDir": folder("Ubi", "Harbor").replace("\\", "/") + "/"}),
                                          ("51", {"InstallDir": folder("Ubi", "Second Game")}), ("52", {})]
    keys["EA Games"] = [("Kart 5", {"Install Dir": folder("EA", "Kart 5") + "\\", "DisplayName": "Kart 5"})]
    keys[stores._UNINSTALL] = [
        ("Uplay Install 50", {"DisplayName": "Harbor Watch"}),
        ("{1}", {"DisplayName": "Star Miners", "InstallLocation": folder("EA", "Star Miners"),
                 "UninstallString": r'"C:\Program Files\Common Files\EAInstaller\Star Miners\Cleanup.exe" uninstall'}),
        ("{2}", {"DisplayName": "Text editor", "InstallLocation": folder("Programs", "Editor"),
                 "UninstallString": r"C:\Programs\Editor\remove.exe"})]
    ubisoft = [("Ubisoft Connect", "Harbor Watch", os.path.join("Ubi", "Harbor")),
               ("Ubisoft Connect", "Second Game", os.path.join("Ubi", "Second Game"))]
    ea = [("EA app", "Kart 5", os.path.join("EA", "Kart 5")),
          ("EA app", "Star Miners", os.path.join("EA", "Star Miners"))]
    check("Ubisoft Connect and EA app: only their games, not the other programs of the PC (%s)" % found(),
          [g for g in found() if g[0] == "Ubisoft Connect"] == ubisoft
          and [g for g in found() if g[0] == "EA app"] == ea)

    # itch.io: the receipts
    for name, game in (("tiny-farm", {"title": "Tiny Farm", "classification": "game"}),
                       ("tool", {"title": "Pixel Tool", "classification": "tool"}), ("bad", "text")):
        write(os.path.join(base, "Roaming", "itch", "apps", name, ".itch", "receipt.json.gz"),
              gzip.compress(json.dumps({"game": game}).encode("utf-8")))
    write(os.path.join(base, "Roaming", "itch", "apps", "cut", ".itch", "receipt.json.gz"),
          gzip.compress(b'{"game": {"title": "Cut"}}')[:-9])
    itch = [("itch.io", "Tiny Farm", os.path.join("Roaming", "itch", "apps", "tiny-farm"))]
    check("itch.io: the games of its receipts (%s)" % found(), [g for g in found() if g[0] == "itch.io"] == itch)

    # Xbox: one folder on each disk
    config = '<?xml version="1.0"?><Game configVersion="1">%s<ShellVisuals DefaultDisplayName="%s"/></Game>'
    write(os.path.join(base, "disk2", ".GamingRoot"), b"RGBX\x01\x00\x00\x00" + "My Games\0".encode("utf-16-le"))
    for disk, name, text in (
            ("disk\\XboxGames", "Halls", config % ("", "Halls &amp; Towers")),
            ("disk2\\My Games", "Track", config % ("", "ms-resource:AppName")),
            ("disk2\\My Games", "Pack", config % ("<MainPackageDependency Name='x'/>", "Track Pack"))):
        write(os.path.join(base, *disk.split("\\"), name, "Content", "MicrosoftGame.config"), text.encode("utf-8"))
    folder("disk", "XboxGames", "GameSave")
    xbox = [("Xbox", "Halls & Towers", os.path.join("disk", "XboxGames", "Halls", "Content")),
            ("Xbox", "Track", os.path.join("disk2", "My Games", "Track", "Content"))]
    check("Xbox: the games of the folder named on each disk, with a name of their own (%s)" % found(),
          [g for g in found() if g[0] == "Xbox"] == xbox)
    keys["EA Games"].append(("Store", {"DisplayName": "Store", "Install Dir": folder("WindowsApps", "Store_1")}))
    keys["EA Games"].append(("Server", {"DisplayName": "Kart Dedicated Server", "Install Dir": folder("EA", "Server")}))
    check("the folder that Windows keeps for itself and the tools are left out",
          not [g for g in found() if g[1] in ("Store", "Kart Dedicated Server")])

    # all together
    steam.installed_games = lambda steam=None: [
        {"appid": "7", "name": "harbor watch", "folder": folder("Ubi", "Harbor")},
        {"appid": "8", "name": "Azure", "folder": folder("steamapps", "common", "Azure")}]
    names = [g[1] for g in found()]
    check("all the stores by name, whatever the capitals; a folder of two stores once, as Steam's with its appid (%s)"
          % names, names == sorted(names, key=str.casefold) and names.count("harbor watch") == 1
          and "Harbor Watch" not in names and len(names) == 14
          and [g["appid"] for g in stores.installed_games() if g["store"] == "Steam"] == ["8", "7"])
    check("the name that a store gives to a folder", stores.name_of(folder("Epic", "Zephyr")) == "Zephyr Islands"
          and stores.name_of(folder("Programs", "Editor")) is None)

    def broken(*_a):
        raise RuntimeError("test")
    steam.installed_games, stores.STORES = broken, (("GOG", broken),) + stores.STORES
    check("a store that cannot be read does not hide the others", len(found()) == 13)
    check("the real registry: a key that does not exist is an empty list, and nothing is written",
          real_registry(r"PatchSmith\No such key") == [] and isinstance(real_registry(stores._UNINSTALL), list))

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
