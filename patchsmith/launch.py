"""How to start a game from PatchSmith ("Start the game", at the end of a translation), only when there is no doubt:
a game installed by Steam is started by Steam, the others with their executable, if it is clear which one it is."""
import os
import re

from . import adapter_unity, steam

_ALREADY_GAME = re.compile(r"(?i)^(game|play|start|run|main|app|client)\.exe$")  # generic, but they are the game
_LAUNCHER = re.compile(r"(?i)launch|bootstrap|start_protected|updater")
# programs next to the game (steam._GENERIC_EXECUTABLES has the installers and the crash reporters)
_TOOL = re.compile(r"(?i)unins|config|setting|option|setup|editor|server|support|tool|benchmark|report|"
                   r"language|register|dedicated|python|ffmpeg|7z|help|manual|readme")


def _executable(folder):
    root = adapter_unity.find_root(folder)
    exe = root and adapter_unity.analyze(root)["exe"]
    if exe:
        return os.path.join(root, exe)
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".exe")]
    except OSError:
        return None
    if any(_LAUNCHER.search(n) for n in names):  # what starts the game is chosen there: maybe not the other one
        return None
    names = [n for n in names if _ALREADY_GAME.match(n) or not steam._GENERIC_EXECUTABLES.match(n)]
    lowercase = {n.lower() for n in names}
    names = [n for n in names if not (n.lower().endswith("-32.exe") and n.lower()[:-7] + ".exe" in lowercase)]
    # (a tool is not started, and with one the other executable is still the game: "Boats.exe", "Config.exe")
    names = [n for n in names if not _TOOL.search(n)]
    return os.path.join(folder, names[0]) if len(names) == 1 else None  # ("Game-32.exe": Ren'Py's for old PCs)


def way(folder):
    """What to open to start the game in the folder: a steam:// address or the path of its executable. None if it is
    not known for sure."""
    if not folder or not os.path.isdir(folder):
        return None
    folder = os.path.abspath(folder)
    try:
        appid = str((steam.game_installed(folder) or {}).get("appid") or "")
    except (OSError, ValueError):  # (steam.SteamError too: without Steam's data the executable remains)
        appid = ""
    return "steam://rungameid/" + appid if appid.isdigit() else _executable(folder)


def start(target):
    """Starts what way() found; the executable from its own folder, as from File Explorer. OSError if it can't."""
    if target.startswith("steam://"):
        os.startfile(target)  # noqa: S606 - Steam's own address for starting a game
    else:
        os.startfile(target, cwd=os.path.dirname(target))  # noqa: S606 - the executable of the game
