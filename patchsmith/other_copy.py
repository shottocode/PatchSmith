"""The translations made with another copy of PatchSmith on this PC.

PatchSmith's data stay next to the program: whoever extracts a new version into another folder, instead of using the
"Update" button, would find it empty (no fixes made by hand, no settings). So each copy notes where its data are, next
to the local translator's folder (see ollama.remember), and a copy that has never translated anything takes them from
the one used last. The versions before 0.7.2 noted nothing: they are also looked for in the folders next to this one,
where the zips are usually extracted. Files are only copied, and only those missing here: the other copy stays as it is.
"""
import glob
import os
import shutil

from . import ollama, project

KEPT = 5  # copies remembered


def _games(folder):
    """{game profile: when it was last written} of the copy of PatchSmith in this folder."""
    output = {}
    for path in glob.glob(os.path.join(glob.escape(folder), "profiles", "*.json")):
        try:
            output[path] = os.path.getmtime(path)
        except OSError:
            pass
    return {p: t for p, t in output.items() if not p.endswith((".stato.json", ".controllo.json"))}


def _last_used(folder):
    """When the data of the copy in this folder were last written: the fixes go into memory, not into the profiles."""
    dates = [0]
    for name in ("profiles", "memory"):
        for path in glob.glob(os.path.join(glob.escape(folder), name, "*.json")):
            try:
                dates.append(os.path.getmtime(path))
            except OSError:
                pass
    return max(dates)


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _known():
    """The folders of the other copies: those that noted themselves and, for versions before 0.7.2, the one with the
    local translator (<copy>/components/ollama)."""
    data = ollama._read_remembered()
    noted = [f for f in data.get("copies") or [] if isinstance(f, str)] if isinstance(data.get("copies"), list) else []
    translator = data.get("folder")
    if isinstance(translator, str) and translator:
        noted.append(os.path.dirname(os.path.dirname(os.path.abspath(translator))))
    return [f for f in noted + _nearby() if not _same(f, project.PROJECT_FOLDER)]


def _nearby():
    """The copies of PatchSmith in the folders next to this one ("PatchSmith", "PatchSmith-0.7.1-windows/PatchSmith"),
    also when this one is in the folder that Windows makes for the zip."""
    output, parent = [], os.path.dirname(os.path.abspath(project.PROJECT_FOLDER))
    for base in dict.fromkeys((parent, os.path.dirname(parent))):
        try:
            names = [n for n in sorted(os.listdir(base)) if n.lower().startswith("patchsmith")]
        except OSError:
            continue
        for folder in [os.path.join(base, n) for n in names]:
            output += [f for f in (folder, os.path.join(folder, "PatchSmith"))
                       if os.path.isfile(os.path.join(f, "patchsmith", "__init__.py"))]
    return output


def remember():
    """This copy has translations: the next one will find them. (Not with the data moved elsewhere, PATCHSMITH_DATA:
    they do not depend on the program's folder.)"""
    if project.DATA_ROOT is None and _games(project.PROJECT_FOLDER):
        before = ollama._read_remembered().get("copies")
        before = [f for f in before if isinstance(f, str)] if isinstance(before, list) else []
        copies = ([project.PROJECT_FOLDER] + [f for f in before if not _same(f, project.PROJECT_FOLDER)])[:KEPT]
        if copies != before:
            ollama._write_remembered(copies=copies)


def take():
    """At startup: if this copy has no translations and another one has, its data come here. Returns (folder of the
    other copy, number of games), or None."""
    if project.DATA_ROOT is not None or _games(project.PROJECT_FOLDER):
        return None
    others = [f for f in _known() if _games(f)]
    if not others:
        return None
    source = max(others, key=_last_used)  # (the same date, one was copied from the other: the first noted, last used)
    # the profiles last, all or none: if something goes wrong, the next start tries again
    names, copied = [n for n in project.USER_DATA if n not in ("logs", "profiles")] + ["profiles"], []
    try:
        for name in names:
            copied.clear()
            _copy(os.path.join(source, name), os.path.join(project.PROJECT_FOLDER, name), copied)
    except OSError:  # (disk full, file in use): as if there were no other copy
        for path in copied if name == "profiles" else ():
            os.remove(path)
        return None
    return source, len(_games(source))


def _copy(source, dest, copied):
    """copied: list that receives the files written."""
    if os.path.isdir(source):
        os.makedirs(dest, exist_ok=True)
        for name in os.listdir(source):
            if not name.endswith((".tmp", ".lock")):
                _copy(os.path.join(source, name), os.path.join(dest, name), copied)
    elif os.path.isfile(source) and not os.path.exists(dest):
        shutil.copy2(source, dest + ".tmp")
        os.replace(dest + ".tmp", dest)
        copied.append(dest)
