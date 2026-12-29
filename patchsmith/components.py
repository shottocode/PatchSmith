"""External components (loaders and plugins) downloaded from the official releases, at pinned versions.

Each component has its URL, size and SHA-256 fingerprint written here: the downloaded file is used
only if the fingerprint matches. The files stay in components/ (cache), so they are downloaded once.
"""
import hashlib
import http.client
import os
import urllib.request
import zipfile

from . import interruption
from .project import components_folder
from .system import https_context

WAITS = (5, 20)  # seconds between the attempts of a download
FOLDER = None  # None: components/ next to the program (project.components_folder); the tests change it


def folder():
    return FOLDER or components_folder()

# name -> {url, file, size, sha256, license, version}
# Fingerprints read from the official GitHub releases API ("digest" field): BepInEx 5 on 2026-10-13,
# XUnity on 2026-12-29.
CATALOG = {
    "bepinex5_x64": {
        "url": "https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.5/BepInEx_win_x64_5.4.23.5.zip",
        "file": "BepInEx_win_x64_5.4.23.5.zip", "size": 639118, "version": "5.4.23.5",
        "sha256": "82f9878551030f54657792c0740d9d51a09500eeae1fba21106b0c441e6732c4", "license": "LGPL-2.1",
    },
    "bepinex5_x86": {
        "url": "https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.5/BepInEx_win_x86_5.4.23.5.zip",
        "file": "BepInEx_win_x86_5.4.23.5.zip", "size": 638544, "version": "5.4.23.5",
        "sha256": "37651c79e40d6f909572a4f461ac25350bb3ef8fe7fbd29f1aa8791a33b84c82", "license": "LGPL-2.1",
    },
    "xunity_bepinex5": {
        "url": "https://github.com/bbepis/XUnity.AutoTranslator/releases/download/v5.6.4/"
               "XUnity.AutoTranslator-BepInEx-5.6.4.zip",
        "file": "XUnity.AutoTranslator-BepInEx-5.6.4.zip", "size": 760364, "version": "5.6.4",
        "sha256": "95e242dc842f09ef1fda87c2d3092fcae5e79141c030f32b7a1fb570065865d7", "license": "MIT",
    },
    # Unity IL2CPP games: BepInEx 6 exists only as builds of the official build server (no GitHub release supports
    # Unity 6). The fingerprint of build 794 was computed on the file downloaded on 2026-12-29 (the server does not
    # publish one). metadata: the IL2CPP metadata versions its Cpp2IL (2022.1.0-development.1772) can read (Unity
    # 6.5.1+ writes 107): with a newer one BepInEx cannot start.
    "bepinex6_il2cpp_x64": {
        "url": "https://builds.bepinex.dev/projects/bepinex_be/794/"
               "BepInEx-Unity.IL2CPP-win-x64-6.0.0-be.794%2B54792c7.zip",
        "file": "BepInEx-Unity.IL2CPP-win-x64-6.0.0-be.794+54792c7.zip", "size": 40460870, "version": "6.0.0-be.794",
        "sha256": "0db23e255f957d8c8e1eb5fa4c3a02487b14b9440eb2864abf30e9ec76ca1f60", "license": "LGPL-2.1",
        "metadata": (23, 108),
    },
    "xunity_bepinex6_il2cpp": {
        "url": "https://github.com/bbepis/XUnity.AutoTranslator/releases/download/v5.6.4/"
               "XUnity.AutoTranslator-BepInEx-IL2CPP-5.6.4.zip",
        "file": "XUnity.AutoTranslator-BepInEx-IL2CPP-5.6.4.zip", "size": 764228, "version": "5.6.4",
        "sha256": "0f3419c7c68bb0aa664bb594efeae15ad7c557e912f9d079f59d184282e7af6d", "license": "MIT",
    },
}


class ComponentError(Exception):
    pass


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def path(name):
    return os.path.join(folder(), CATALOG[name]["file"])


def is_available(name):
    """True if the component is already in the cache and intact."""
    p = path(name)
    return os.path.exists(p) and _sha256(p) == CATALOG[name]["sha256"]


def _worth_retrying(error):
    """False for the errors that would come back the same: a page that does not exist or is refused."""
    code = getattr(error, "code", None)  # (urllib.error.HTTPError)
    return code in (408, 429) or code >= 500 if isinstance(code, int) else True


def obtain(name, log=print, attempts=len(WAITS) + 1):
    """Path of the component's file, downloading it if needed. Always verifies the fingerprint. attempts=1 for who can
    do without it: no waits, and no instructions to download it by hand."""
    entry = CATALOG[name]
    if is_available(name):
        return path(name)
    os.makedirs(folder(), exist_ok=True)
    log("  downloading %s (%d KB) from %s" % (entry["file"], entry["size"] // 1024, entry["url"]))
    for attempt in range(attempts):
        try:
            return _download(name)
        except (OSError, http.client.HTTPException) as e:
            if attempt + 1 < attempts and _worth_retrying(e):
                log("    connection lost (%s): retrying in %d seconds..." % (type(e).__name__, WAITS[attempt]))
                interruption.wait_for(WAITS[attempt])
                continue
            if attempts == 1:
                raise ComponentError("Download of %s failed: %s" % (entry["file"], e)) from e
            raise ComponentError(
                "Download of %s failed: %s\n\nTry again later. If it keeps failing, download this file with your "
                "browser:\n%s\nand put it in this folder as it is, without extracting it:\n%s\nThen try again: "
                "PatchSmith will use it." % (entry["file"], e, entry["url"], folder())) from e


def _download(name):
    entry = CATALOG[name]
    dest_lang = path(name)
    temp_file = dest_lang + ".scaricamento"
    req = urllib.request.Request(entry["url"], headers={"User-Agent": "Mozilla/5.0 (patchsmith)"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=https_context()) as response, \
                open(temp_file, "wb") as f:
            read_items = 0
            for block in iter(lambda: response.read(1 << 16), b""):
                interruption.check()
                read_items += len(block)
                if read_items > entry["size"] * 2 + 1_000_000:
                    raise ComponentError("%s: The downloaded file is too large, download interrupted" % name)
                f.write(block)
        if read_items < entry["size"]:  # (the connection closed halfway is not an error for urllib)
            raise ConnectionError("%d KB out of %d received" % (read_items // 1024, entry["size"] // 1024))
    except BaseException:  # "Stop" too: no half-finished downloads
        if os.path.exists(temp_file):
            os.remove(temp_file)
        raise
    fingerprint = _sha256(temp_file)
    if fingerprint != entry["sha256"]:
        os.remove(temp_file)
        raise ComponentError("%s: SHA-256 hash different from the expected one (%s): file discarded for safety"
                               % (name, fingerprint))
    os.replace(temp_file, dest_lang)
    return dest_lang


def zip_entries(name):
    """Paths (with /) contained in the component's zip."""
    with zipfile.ZipFile(path(name)) as z:
        return [i.filename for i in z.infolist()]
