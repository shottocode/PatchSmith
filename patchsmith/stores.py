"""The games installed by the stores on this PC, for the "Installed games…" window: Steam (steam.installed_games), Epic
Games, GOG, Ubisoft Connect, EA app, itch.io and Xbox (Microsoft Store).

Read only and without network: each store says what it installed in its own plain files or in the Windows registry.
- Epic Games: ProgramData\\Epic\\EpicGamesLauncher\\Data\\Manifests\\*.item (JSON);
- GOG: the registry (GOG.com\\Games), and the goggame-<id>.info files where GOG Galaxy and its installers put the games;
- Ubisoft Connect: the registry (Ubisoft\\Launcher\\Installs; the names are in the list of installed programs);
- EA app: the registry (EA Games, and the programs that EA's installer added to that list);
- itch.io: the receipt that its app leaves in each game (.itch\\receipt.json.gz);
- Xbox: <drive>\\XboxGames (or the folder named in <drive>\\.GamingRoot), with a MicrosoftGame.config in each game. The
  games that Windows does not let the user change (in WindowsApps, or protected by their developer) are left out.
Add-ons (DLC), engines and tools are left out, as well as the folders that are no longer there; missing or damaged data
is ignored: the other games are still listed.
"""
import glob
import gzip
import html
import json
import os
import re

from . import steam

MAX_FILE = 4 << 20  # bytes read of one of the stores' files: they are a few KB
_UNINSTALL = r"Microsoft\Windows\CurrentVersion\Uninstall"
GOG_FOLDER_WORDS = "GOG Games"
EA_KEY_WORDS = "EA Games"
EA_FOLDER_WORDS = ("Install Dir", "InstallDir")
_TOOL = re.compile(r"\b(dedicated server|redistributables?|sdk|soundtrack|artbook)\b", re.I)


def _registry(path):
    """[(subkey name, {value name: value})] of HKEY_LOCAL_MACHINE\\SOFTWARE\\<path>, of the 32 and 64-bit programs."""
    try:
        import winreg
    except ImportError:
        return []
    output = []
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + path, 0, winreg.KEY_READ | view) as key:
                names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
                for name in names:
                    try:
                        with winreg.OpenKey(key, name, 0, winreg.KEY_READ | view) as k:
                            values = [winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1])]
                    except OSError:
                        continue
                    output.append((name, {v: data for v, data, _kind in values}))
        except OSError:  # no such key: the store is not there
            continue
    return output


def _value(values, *names):
    """The first of the values (names in any case) that is a text, without spaces around; '' if there is none."""
    lowercase = {str(k).lower(): v for k, v in values.items()} if isinstance(values, dict) else {}
    for name in names:
        v = lowercase.get(name.lower())
        if isinstance(v, int) and not isinstance(v, bool):
            v = str(v)
        if isinstance(v, str) and v.strip().strip("\x00"):
            return v.strip().strip("\x00").strip()
    return ""


def _json(path):
    """The dictionary in a JSON file (also compressed), or None."""
    try:
        with (gzip.open if path.lower().endswith(".gz") else open)(path, "rb") as f:
            data = json.loads(f.read(MAX_FILE).decode("utf-8-sig"))
    except (OSError, EOFError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _fixed_drives():
    """The PC's disks ("C:\\"), without network, removable and optical ones."""
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        present = kernel.GetLogicalDrives()
        drives = ["%s:\\" % chr(65 + i) for i in range(26) if present >> i & 1]
        return [d for d in drives if kernel.GetDriveTypeW(ctypes.c_wchar_p(d)) == 3]
    except (AttributeError, OSError):
        return []


def _can_be_changed(folder):
    """False if Windows does not let this user add files to the folder (only the permission is asked: nothing is
    written)."""
    try:
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = ctypes.c_void_p
        # FILE_ADD_FILE; shared with everybody; OPEN_EXISTING; FILE_FLAG_BACKUP_SEMANTICS (needed for a folder)
        handle = kernel.CreateFileW(ctypes.c_wchar_p(folder), 0x2, 7, None, 3, 0x02000000, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            return ctypes.get_last_error() != 5  # ERROR_ACCESS_DENIED
        kernel.CloseHandle(ctypes.c_void_p(handle))
    except (AttributeError, OSError):
        pass
    return True


# --- stores -----------------------------------------------------------------------------------------------------

def epic_games(folder=None):
    folder = folder or os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData",
                                    r"Epic\EpicGamesLauncher\Data\Manifests")
    output = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.item"))):
        data = _json(path)
        if data is None or data.get("bIsIncompleteInstall") is True:
            continue
        categories = data.get("AppCategories")
        categories = {str(c).lower() for c in categories} if isinstance(categories, list) else set()
        app, main = _value(data, "AppName"), _value(data, "MainGameAppName")
        if categories and "games" not in categories or "addons" in categories or app.startswith("UE_") or \
                main and app and main != app:  # Unreal Engine, its plugins, the add-ons of a game
            continue
        output.append((_value(data, "DisplayName"), _value(data, "InstallLocation")))
    return output


def _gog_info(folder):
    """The game's name from its goggame-<id>.info files (there is one for each add-on, too); None if it has none."""
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "goggame-*.info"))):
        data = _json(path)
        if data and _value(data, "gameId") and _value(data, "gameId") == (
                _value(data, "rootGameId") or _value(data, "gameId")):
            return _value(data, "name")
    return None


def _gog_folders():
    """The folders where GOG Galaxy and GOG's installers put the games (for those without their registry key)."""
    galaxy = os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData", r"GOG.com\Galaxy\config.json")
    library = _value(_json(galaxy) or {}, "libraryPath")
    return [f for f in (library, (os.environ.get("SystemDrive") or "C:") + os.sep + GOG_FOLDER_WORDS) if f]


def gog_games():
    output = []
    for _key, values in _registry(r"GOG.com\Games"):
        folder = _value(values, "path")
        if folder and not _value(values, "dependsOn"):  # (an add-on depends on its game)
            output.append((_value(values, "gameName") or _gog_info(folder) or "", folder))
    for library in _gog_folders():
        for folder in sorted(glob.glob(os.path.join(glob.escape(library), "*", ""))):
            name = _gog_info(folder)
            if name:
                output.append((name, folder))
    return output


def ubisoft_games():
    names = {}
    installed = _registry(r"Ubisoft\Launcher\Installs")
    if installed:
        for key, values in _registry(_UNINSTALL):
            m = re.fullmatch(r"Uplay Install (\d+)", key)
            if m:
                names[m.group(1)] = _value(values, "DisplayName")
    return [(names.get(key, ""), _value(values, "InstallDir")) for key, values in installed]


def ea_games():
    output = [(_value(values, "DisplayName") or key, _value(values, *EA_FOLDER_WORDS))
              for key, values in _registry(EA_KEY_WORDS)]
    for _key, values in _registry(_UNINSTALL):  # (also the games of EA's other labels)
        if "\\eainstaller\\" in _value(values, "UninstallString").lower():
            output.append((_value(values, "DisplayName"), _value(values, "InstallLocation")))
    return output


def itch_games(folder=None):
    folder = folder or os.path.join(os.environ.get("APPDATA") or "", "itch", "apps")
    output = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*", ".itch", "receipt.json.gz"))):
        game = (_json(path) or {}).get("game")
        if isinstance(game, dict) and (_value(game, "classification") or "game") == "game":
            output.append((_value(game, "title"), os.path.dirname(os.path.dirname(path))))
    return output


def _xbox_folder(drive):
    """The folder of the Xbox games on a disk: written in <drive>\\.GamingRoot ("RGBX", a number, the name)."""
    name = ""
    try:
        with open(os.path.join(drive, ".GamingRoot"), "rb") as f:
            data = f.read(1024)
        if data[:4] == b"RGBX":
            name = data[8:8 + (len(data) - 8) // 2 * 2].decode("utf-16-le", "ignore").split("\x00")[0]
    except OSError:
        pass
    return os.path.join(drive, name.lstrip("\\/") or "XboxGames")


def xbox_games(drives=None):
    output = []
    for drive in _fixed_drives() if drives is None else drives:
        for path in sorted(glob.glob(os.path.join(glob.escape(_xbox_folder(drive)), "*", "Content",
                                                  "MicrosoftGame.config"))):
            try:
                with open(path, encoding="utf-8-sig", errors="replace") as f:
                    text = f.read(MAX_FILE)
            except OSError:
                continue
            if re.search(r"<(MainPackageDependency|TargetDeviceFamilyForDLC)\b", text):  # an add-on
                continue
            m = re.search(r'\bDefaultDisplayName\s*=\s*"([^"]+)"', text)
            name = html.unescape(m.group(1)).strip() if m else ""
            content = os.path.dirname(path)
            if not _can_be_changed(content):
                continue
            output.append(("" if name.lower().startswith("ms-resource") else name, content))
    return output


# (name shown, function): the first store that has a folder is the one shown for it. Steam comes first: the games
# with a program of another store of their own (e.g. Ubisoft's) keep Steam's data on their languages
STORES = (("Epic Games", epic_games), ("GOG", gog_games), ("Ubisoft Connect", ubisoft_games), ("EA app", ea_games),
          ("itch.io", itch_games), ("Xbox", xbox_games))


def _not_a_game(folder):
    """True for a whole disk, and for the folder of the Microsoft Store that Windows keeps for itself."""
    folder = os.path.normcase(os.path.normpath(folder))
    return os.path.dirname(folder) == folder or "windowsapps" in folder.split(os.sep)


def _folder_name(folder):
    parts = [p for p in os.path.normpath(folder).split(os.sep) if p]
    return parts[-2] if len(parts) > 1 and parts[-1].lower() == "content" else parts[-1]


def installed_games():
    """[{'store', 'name', 'folder', 'appid' (Steam)}] of all the stores, by name; the same folder only once."""
    found = []
    try:
        found += [dict(g, store="Steam") for g in steam.installed_games() or ()]
    except Exception:  # noqa: BLE001 - one store that cannot be read must not hide the others
        pass
    for store, read in STORES:
        try:
            for name, folder in read():
                if not folder or not os.path.isabs(folder) or not os.path.isdir(folder) or _not_a_game(folder):
                    continue
                folder = os.path.normpath(folder)
                name = " ".join(name.split()) or _folder_name(folder)
                if not _TOOL.search(name):
                    found.append({"store": store, "name": name, "folder": folder})
        except Exception:  # noqa: BLE001 - as above
            continue
    seen, output = set(), []
    for game in found:
        keys = steam._path_keys(game["folder"])
        if keys & seen:
            continue
        seen |= keys
        output.append(game)
    return sorted(output, key=lambda g: (g["name"].casefold(), g["folder"].casefold()))


def name_of(folder):
    """The name that a store gives to the game in the folder, or None."""
    keys = steam._path_keys(folder)
    return next((g["name"] for g in installed_games() if keys & steam._path_keys(g["folder"])), None)
