"""Local translator: Ollama (https://ollama.com, MIT license) with the Hy-MT3 models of Tencent (Apache 2.0 License).
The versions before 0.8.0 used the TranslateGemma models (Gemma Terms of Use): whoever has them can go on using them.

Everything is in PatchSmith's folder (components/ollama: program and models), nothing is installed in the system:
- the server starts only during a translation, on a local port of its own (127.0.0.1, 11435-11444), and is
  closed at the end; a Windows "Job Object" closes it anyway if PatchSmith stops abruptly;
- the user's OLLAMA_* and LLAMA_ARG_* variables are removed from the server's environment and PatchSmith's are set
  (models on D:, no cloud features);
- the server does not keep the requests already answered: by default it does, up to 8 GB of memory, and writes the list
  of them all in its log at every new one (1.4 GB after 7,900 texts), while here no text is asked twice;
- calls to the local server never go through a system proxy.
On C: Ollama writes only a small key in %USERPROFILE%\\.ollama, and PatchSmith remembers where the local translator
is in %LOCALAPPDATA%\\PatchSmith\\local-translator.json: another copy of PatchSmith on the same PC (or the next version,
extracted in another folder) uses the same one instead of downloading the gigabytes again (see folder).
"""
import ctypes
import glob
import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

from . import interruption, progress
from .system import https_context

VERSION = "0.40.4"
ZIP_URL = "https://github.com/ollama/ollama/releases/download/v0.40.4/ollama-windows-amd64.zip"
ZIP_SIZE = 1469916992
SHA256_ZIP = "7485a1172f8527db4342a63521b9342fc466185ff0855da378cc864ecf6354cf"
# "weights": how the SHA-256 of the file with the model begins (see _weights). Tests on an RTX 3060 Ti with 8 GB
MODELS = {
    "1.8b": {"name": "hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M", "weights": "bae6e5911036", "gb": 1.4,
             "label": "Fast (Hy-MT3 1.8B)", "seconds_per_text": 0.1, "startup_seconds": 15, "parallel": 4},
    "7b": {"name": "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "weights": "e08a5098918c", "gb": 5.2,
           "label": "Quality (Hy-MT3 7B)", "seconds_per_text": 0.23, "startup_seconds": 40, "parallel": 2},
    # those of the versions before 0.8.0: used if they are already downloaded, no longer proposed
    "4b": {"name": "translategemma:4b-it-q4_K_M", "weights": "bdbf939b402e", "gb": 3.3,
           "label": "Fast (TranslateGemma 4B)", "seconds_per_text": 0.25, "startup_seconds": 30,
           "parallel": 4, "former": True},
    "12b": {"name": "translategemma:12b-it-q4_K_M", "weights": "1b2b95e2f0eb", "gb": 8.1,
            "label": "Quality (TranslateGemma 12B)", "seconds_per_text": 2.5, "startup_seconds": 80, "former": True},
}
FAST, QUALITY = ("1.8b", "4b"), ("7b", "12b")  # the best one first
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LocalError(Exception):
    """The local translator is not installed, does not start or does not have enough memory."""


# where the local translator was installed, for the other copies of PatchSmith on this PC (and the next versions,
# extracted in another folder): %LOCALAPPDATA%\PatchSmith\local-translator.json, {"folder": ...,
# "pace": {model: seconds for a line}, "copies": [folders of the copies with translations, see other_copy]}
REMEMBERED = ("PatchSmith", "local-translator.json")


def folder():
    """The local translator's folder (program and models). This copy's components/ollama, unless the folder
    remembered by another copy (see remember) has what this one lacks: the models first (gigabytes), then the
    program. Read only."""
    from . import project
    own = project.components_folder("ollama")
    remembered = _remembered()
    candidates = [own]
    if remembered and os.path.normcase(os.path.abspath(remembered)) != os.path.normcase(os.path.abspath(own)):
        candidates.append(remembered)
    score = {f: (_has_models(f), os.path.isfile(_program_in(f)), f == own) for f in candidates}
    best = max(candidates, key=lambda f: score[f])
    return best if any(score[best][:2]) else own  # (nothing anywhere: a new installation goes next to this copy)


def remember():
    """After an installation and when the local translator starts: its folder, if complete, is remembered for the
    other copies of PatchSmith on this PC."""
    f = folder()
    if _has_models(f) and os.path.isfile(_program_in(f)):
        _remember(f)


def _program_in(f):
    return os.path.join(f, VERSION, "ollama.exe")


def _has_models(f):
    return any(os.path.isfile(_manifest(k, os.path.join(f, "modelli"))) for k in MODELS)


def _manifest(key, models):
    """The file that Ollama writes in its folder of the models when the download of this one is complete."""
    name, tag = MODELS[key]["name"].split(":")
    name = name if "/" in name else "registry.ollama.ai/library/" + name
    return os.path.join(models, "manifests", *name.split("/"), tag)


def _remembered_path():
    base = os.environ.get("LOCALAPPDATA")
    return os.path.join(base, *REMEMBERED) if base else None


def _read_remembered():
    path = _remembered_path()
    try:
        with open(path or "", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_remembered(**changes):
    path = _remembered_path()
    if not path:
        return
    try:
        data = dict(_read_remembered(), **changes)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_file = path + ".tmp"
        with open(temp_file, "w", encoding="utf-8") as out:
            json.dump(data, out)
        os.replace(temp_file, path)
    except OSError:  # (not essential: this copy works anyway)
        pass


def _remembered():
    value_ = _read_remembered().get("folder")
    return value_ if isinstance(value_, str) and os.path.isdir(value_) else None


def _remember(f):
    if _remembered() != f:
        _write_remembered(folder=f)


# --- how long a translation takes ----------------------------------------------------------------------------------

def units(chars):
    """The work of a line of this length, compared with one of 40 characters (MODELS: seconds_per_text)."""
    return 0.5 + chars / 80


def pace(key):
    """Seconds for a line of 40 characters: as measured on this PC in the last translation with this model, otherwise
    in the tests on an RTX 3060 Ti with 8 GB (longer if the model does not fit in the graphics card)."""
    measured = _read_remembered().get("pace")
    value_ = measured.get(key) if isinstance(measured, dict) else None
    if isinstance(value_, (int, float)) and 0.01 <= value_ <= 1000:
        return value_
    return MODELS[key]["seconds_per_text"] * (PARTLY_OUTSIDE if partly_outside(key) else 1)


def partly_outside(key):
    """True if a part of this model stays outside the graphics card (the time of the 12B already counts it)."""
    gb = video_memory() if key == "7b" else None
    return gb is not None and gb < FULL_SPEED


def remember_pace(key, seconds):
    measured = _read_remembered().get("pace")
    _write_remembered(pace=dict(measured if isinstance(measured, dict) else {}, **{key: round(seconds, 3)}))


def expected_seconds(key, lengths, ready=False):
    """Expected seconds to translate texts of these lengths. ready: the model is already loaded."""
    return (0 if ready else MODELS[key]["startup_seconds"]) + pace(key) * sum(units(c) for c in lengths)


def program():
    return _program_in(folder())


def models_folder():
    return os.path.join(folder(), "modelli")


def installed():
    return os.path.isfile(program())


def model_present(key):
    """True if the model is already downloaded (its manifest is checked, without starting the server)."""
    return os.path.isfile(_manifest(key, models_folder()))


def _weights(key):
    """The SHA-256 of the file with the model, as Ollama checked it when it was downloaded."""
    try:
        with open(_manifest(key, models_folder()), encoding="utf-8") as f:
            return next(x["digest"] for x in json.load(f)["layers"] if x["mediaType"].endswith(".image.model"))[7:]
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return ""


def _best(keys):
    return next((k for k in keys if model_present(k)), keys[0])


def fast_model():
    """The Fast model to use: the one that is downloaded, otherwise the one to download."""
    return _best(FAST)


def quality_model():
    return _best(QUALITY)


# GB of memory of the graphics card from which a Quality model is proposed, and recommended (cards of 6 GB report ~5.9,
# of 8 GB ~7.9). In between a part of it stays outside the card: with 69% inside, 1.4 s per text instead of 0.2
THRESHOLDS, FULL_SPEED, PARTLY_OUTSIDE = {"7b": 5.5, "12b": 7.5}, 7.5, 5
_VIDEO_MEMORY = []  # the video memory already looked up (once per PatchSmith start)


def _nvidia_smi_program():
    """nvidia-smi.exe of the NVIDIA driver (System32, the NVSMI folder of old drivers, then the PATH), or None. Never
    from the current folder: a program with that name put there (for example in the folder of a downloaded game)
    must not start. Outside Windows: the one in the PATH."""
    if not sys.platform.startswith("win"):
        return shutil.which("nvidia-smi")
    candidates = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe"),
                 os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI",
                              "nvidia-smi.exe")]
    candidates += [os.path.join(d.strip().strip('"'), "nvidia-smi.exe")
                  for d in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(d.strip().strip('"'))]
    current_name = os.path.normcase(os.path.abspath(os.getcwd()))
    return next((p for p in candidates if os.path.isfile(p)
                 and os.path.normcase(os.path.dirname(os.path.abspath(p))) != current_name), None)


def _nvidia_smi():
    """GB of the largest NVIDIA card, from nvidia-smi (it comes with the NVIDIA driver), or None."""
    program = _nvidia_smi_program()
    if not program:
        return None
    try:
        r = subprocess.run([program, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, timeout=10, creationflags=0x08000000 if sys.platform.startswith("win")
                           else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    values = [int(x) for x in r.stdout.decode("ascii", "replace").split() if x.isdigit()]  # MiB
    return max(values) / 1024 if r.returncode == 0 and values else None


def _video_registry():
    """GB of the largest video card according to its driver (Windows registry, read-only), or None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import winreg
        class_ = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}")
    except OSError:
        return None
    values, i = [], 0
    with class_:
        while True:
            try:
                name = winreg.EnumKey(class_, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(class_, name) as sheet:
                    value_, _ = winreg.QueryValueEx(sheet, "HardwareInformation.qwMemorySize")
            except OSError:
                continue
            if isinstance(value_, bytes):
                value_ = int.from_bytes(value_[:8], "little")
            if isinstance(value_, int) and value_ > 0:
                values.append(value_ / 1024 ** 3)
    return max(values) if values else None


def _wmi_video():
    """GB of the largest video card from WMI (PowerShell, read-only), or None. WMI goes up to 4 GB at most:
    a 4 GB value means "at least 4"."""
    if not sys.platform.startswith("win"):
        return None
    # the full path: with the name alone Windows would look in the current folder first
    powershell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                              "powershell.exe")
    if not os.path.isfile(powershell):
        return None
    try:
        r = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command",
                            "(Get-CimInstance Win32_VideoController).AdapterRAM"], capture_output=True, timeout=20,
                           creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError):
        return None
    values = [int(x) for x in r.stdout.decode("ascii", "replace").split() if x.isdigit()]
    if not values or max(values) >= 0xF0000000:  # at the 4 GB limit: the real memory is not known
        return None
    return max(values) / 1024 ** 3


def video_memory():
    """GB of memory of the video card (the largest), read without installing or downloading anything: nvidia-smi if
    available (NVIDIA driver), then the Windows registry (the value written by the driver), then WMI with PowerShell.
    None if not known. It is looked up only once."""
    if not _VIDEO_MEMORY:
        value_ = None
        for search in (_nvidia_smi, _video_registry, _wmi_video):
            try:
                value_ = search()
            except Exception:  # noqa: BLE001 - only a recommendation: an error here must not stop anything
                value_ = None
            if value_:
                break
        _VIDEO_MEMORY.append(value_)
    return _VIDEO_MEMORY[0]


def recommended_model(gb=None):
    """(model key, reason for the player): the Quality model (makes fewer mistakes, but is slower) if the graphics
    card has enough memory for it (THRESHOLDS), otherwise the Fast one."""
    gb = video_memory() if gb is None else gb
    if gb is None:
        return "1.8b", ("I can't tell how much memory your graphics card has: I recommend the Fast model, which works "
                        "on almost all PCs.")
    if gb >= FULL_SPEED:
        return "7b", ("Your graphics card has %s GB of memory: I recommend the Quality model, which makes fewer "
                      "mistakes (it's slower than the Fast one)." % _gb(gb))
    return "1.8b", ("Your graphics card has %s GB of memory: I recommend the Fast model. The Quality model needs "
                    "8 GB to go at full speed." % _gb(gb))


CARD_THRESHOLD = 1.9  # GB: below this (integrated graphics or old card) even the Fast model runs on the processor
MIN_RAM = 8  # GB of PC memory: below this, even the Fast model leaves little to the rest of Windows


def pc_memory():
    """GB of memory (RAM) of the PC, or None if not known."""
    if not sys.platform.startswith("win"):
        return None
    import ctypes

    class _MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    state = _MemoryStatus()
    state.dwLength = ctypes.sizeof(_MemoryStatus)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
            return state.ullTotalPhys / 1024 ** 3
    except (OSError, AttributeError):
        pass
    return None


def performance_warning(gb_video=None, gb_ram=None):
    """Text to show BEFORE downloading if this PC will make the local translator slow ('' if it is fine or not
    known): without a suitable video card (integrated graphics, old cards or cards with little memory) the model runs
    on the CPU, many times slower; with little RAM the rest of the PC slows down too."""
    gb_video = video_memory() if gb_video is None else gb_video
    gb_ram = pc_memory() if gb_ram is None else gb_ram
    warnings = []
    if gb_video is not None and gb_video < CARD_THRESHOLD:
        warnings.append("The graphics card in this PC has %s GB of memory (or it's the integrated graphics in the "
                        "processor): the local translator will primarily use the processor, and will be much slower, "
                        "possibly 10-20 times slower. A game with 2,000 sentences could take an hour or more instead "
                        "of just a few minutes." % _gb(gb_video))
    if gb_ram is not None and gb_ram < MIN_RAM:
        warnings.append("Your PC has %s GB of memory (RAM): while translating, the model uses about 4, and the rest of "
                        "the PC may slow down." % _gb(gb_ram))
    if not warnings:
        return ""
    return " ".join(warnings) + (" It works anyway; alternatively you can use DeepL with your free key (500,000 "
                                 "characters per month, nothing to install).")


def _gb(value_):
    text = "%.1f" % value_
    return text[:-2] if text.endswith(".0") else text


def default_model():
    """The best one already downloaded: the Quality model is downloaded only if the user chooses it, so if it is there
    it is wanted."""
    return next((k for k in QUALITY + FAST if model_present(k)), FAST[0])


def in_use(key):
    """The model saved in the settings; for one of the earlier versions that is no longer (or never was) downloaded, the
    one that took its place."""
    return next((keys[0] for keys in (FAST, QUALITY) if key in keys and not model_present(key)), key)


def offered():
    """The models to list: the two to choose from, and those of the earlier versions if they are downloaded."""
    return [k for k in MODELS if not MODELS[k].get("former") or model_present(k)]


def state():
    """'ready', 'the model is missing' or 'not installed' (for the interface)."""
    if not installed():
        return "not installed"
    present = [k for k in MODELS if model_present(k)]
    return "ready" if present else "the model is missing"


# --- Job Object: the server dies with PatchSmith ---------------------------------------------------

class _BASE(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32)]


class _IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("R", "W", "O", "RB", "WB", "OB")]


class _EXTENDED(ctypes.Structure):
    _fields_ = [("Base", _BASE), ("Io", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _bind_to_job(pid):
    """Puts the process in a Job Object that is closed (with all its children) when PatchSmith exits."""
    if not sys.platform.startswith("win"):
        return None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = ctypes.c_void_p
        k32.OpenProcess.restype = ctypes.c_void_p
        job = k32.CreateJobObjectW(None, None)
        info = _EXTENDED()
        info.Base.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not job or not k32.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        process = k32.OpenProcess(0x0101, False, pid)  # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        if not process:
            return None
        ok = k32.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(process))
        k32.CloseHandle(ctypes.c_void_p(process))
        return job if ok else None
    except (OSError, AttributeError):
        return None


# --- server ---------------------------------------------------------------------------------------

def _port_busy(port):
    """True if something already answers on this port (also listening on 0.0.0.0 or [::])."""
    for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as c:
                c.settimeout(0.2)
                if c.connect_ex((address, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def _free_port():
    for port in range(11435, 11445):
        if _port_busy(port):
            continue
        s = socket.socket()
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    raise LocalError("No free port available for the local translator (11435-11444).")


_LOG_LIMIT = 5 * 1024 * 1024


def _shorten_log():
    """Of a large log only the last part stays. Nothing happens if another PatchSmith is writing in it."""
    path = os.path.join(folder(), "server.log")
    try:
        if os.path.getsize(path) > _LOG_LIMIT:
            with open(path, "rb") as f:
                f.seek(-_LOG_LIMIT // 5, os.SEEK_END)
                last = f.read().partition(b"\n")[2]
            with open(path + ".tmp", "wb") as f:
                f.write(last)
            os.replace(path + ".tmp", path)
        for rest in (path + ".tmp", path + ".1"):  # (.1: up to 0.19.0, also gigabytes)
            if os.path.exists(rest):
                os.remove(rest)
    except OSError:
        pass


BLOCKED = ("Windows or the antivirus did not let the local translator start (%s: %s). Allow PatchSmith's folder in the "
           "antivirus, or choose another translator.")


class Server:
    """PatchSmith's Ollama server: started with launch(), closed with close() (or with 'with')."""

    def __init__(self, log=print, executable=None, startup_wait=180.0, command=None, parallel=1):
        self.log = log
        self.executable = executable or program()
        self.command = command or [self.executable]  # the tests use a simulated Ollama
        self.startup_wait = startup_wait
        self.parallel = max(1, int(parallel))  # requests processed together by the video card
        self.process = None
        self.port = None
        self._job = None
        self._log_file = None
        self._log_start = 0  # position in the log at startup: errors show only this run's lines

    def __enter__(self):
        try:
            self.launch()
        except BaseException:  # Stop or error during startup: the server just launched does not stay on
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    @property
    def active(self):
        return self.process is not None and self.process.poll() is None

    def launch(self):
        if self.active:
            return
        if not os.path.isfile(self.command[0]):
            raise LocalError("The local translator is not installed: choose 'Local translator' and press 'Install'.")
        os.makedirs(models_folder(), exist_ok=True)
        temp_path = os.path.join(folder(), "tmp")
        os.makedirs(temp_path, exist_ok=True)
        remember()
        self.port = _free_port()
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("OLLAMA_", "LLAMA_ARG_")) and k.upper() != "HTTP_PROXY"}
        env.update(OLLAMA_HOST="127.0.0.1:%d" % self.port, OLLAMA_MODELS=models_folder(), OLLAMA_NO_CLOUD="1",
                   OLLAMA_KEEP_ALIVE="30m", OLLAMA_NUM_PARALLEL=str(self.parallel), OLLAMA_MAX_LOADED_MODELS="1",
                   OLLAMA_CONTEXT_LENGTH="2048", OLLAMA_NOPRUNE="1", LLAMA_ARG_CACHE_RAM="0",
                   TEMP=temp_path, TMP=temp_path)
        if not any(k.upper() == "HTTPS_PROXY" for k in env):
            # proxy set only in Windows (registry): Ollama, written in Go, reads only the variables
            proxy = urllib.request.getproxies().get("https")
            if proxy:
                env["HTTPS_PROXY"] = proxy
        env["NO_PROXY"] = ",".join(x for x in (env.pop("NO_PROXY", ""), "127.0.0.1,localhost") if x)
        _shorten_log()
        self._log_file = open(os.path.join(folder(), "server.log"), "ab")
        self._log_start = self._log_file.tell()
        try:
            self.process = subprocess.Popen(
                self.command + ["serve"], env=env, cwd=os.path.dirname(self.command[0]), stdin=subprocess.DEVNULL,
                stdout=self._log_file, stderr=subprocess.STDOUT,
                creationflags=(0x08000000 | 0x00000200) if sys.platform.startswith("win") else 0)
        except OSError as e:
            self.close()
            raise LocalError(BLOCKED % (os.path.basename(self.command[0]), e.strerror or type(e).__name__)) from None
        try:
            self._job = _bind_to_job(self.process.pid)
            limit = time.monotonic() + self.startup_wait
            while time.monotonic() < limit:
                interruption.check()
                if self.process.poll() is not None:
                    raise LocalError("The local translator didn't start:\n%s" % _log_tail(self._log_start))
                try:
                    version = self.call("/api/version", timeout=2).get("version")
                except (OSError, ValueError, AttributeError):
                    time.sleep(0.25)
                    continue
                # is it our server answering (not another program on the same port)?
                if version == VERSION and self.process.poll() is None:
                    return
                time.sleep(0.25)
            raise LocalError("The local translator is not responding after %d seconds:\n%s"
                               % (self.startup_wait, _log_tail(self._log_start)))
        except BaseException:  # error, Stop or Ctrl+C during startup: no server left on
            self.close()
            raise

    def call(self, path, data=None, timeout=180):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(data).encode("utf-8") if data is not None else None,
                                     headers={"Content-Type": "application/json"})
        with _NO_PROXY.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")

    def cards(self):
        """The graphics cards Ollama found at this startup (see graphics_cards)."""
        return graphics_cards(self._log_start) if self.process is not None else []

    def stream(self, path, data, timeout=3600):
        """NDJSON lines of a streaming response (e.g. /api/pull)."""
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(data).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with _NO_PROXY.open(req, timeout=timeout) as r:
            for line in r:
                interruption.check()
                if line.strip():
                    yield json.loads(line.decode("utf-8"))

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                if sys.platform.startswith("win"):
                    subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True,
                                   creationflags=0x08000000)
                else:
                    self.process.kill()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            self.process = None
        if self._job:
            try:
                ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self._job))
            except (OSError, AttributeError):
                pass
            self._job = None
        if self._log_file:
            self._log_file.close()
            self._log_file = None
            _shorten_log()


def _log_tail(from_pos=0, lines=15):
    """The last lines of the log written from 'from_pos' onwards (at most the last 64 KB)."""
    try:
        with open(os.path.join(folder(), "server.log"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(from_pos, f.tell() - 65536))
            text = f.read().decode("utf-8", "replace").splitlines()[-lines:]
        return "\n".join(text) or "(The server hasn't written anything)"
    except OSError:
        return "(server log not available)"


_LOG_FIELD = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S*)')


def graphics_cards(from_pos=0):
    """What Ollama says about the graphics cards when it starts (from 'from_pos' in its log): the ones it uses, with the
    library that drives them ('AMD Radeon RX 7800 XT (Vulkan, 16.0 GiB)'), and those built into the processor, which it
    leaves out. [] if it says nothing (or only the processor is left)."""
    try:
        with open(os.path.join(folder(), "server.log"), "rb") as f:
            f.seek(from_pos)
            text = f.read(262144).decode("utf-8", "replace")  # (it writes them at the beginning)
    except OSError:
        return []
    cards = []
    for line in text.splitlines():
        used = 'msg="inference compute"' in line
        if not used and 'msg="dropping integrated GPU' not in line:
            continue
        data = {k: v.strip('"') for k, v in _LOG_FIELD.findall(line)}
        if data.get("library", "cpu").lower() == "cpu":
            continue
        details = [data["library"], data.get("total") if used else "built into the processor: not used"]
        card = "%s (%s)" % (data.get("description") or data.get("name") or "?", ", ".join(d for d in details if d))
        if card not in cards:
            cards.append(card)
    return cards


# --- installation (only with the user's consent) --------------------------------------------------------

def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


PARTIAL = ".scaricamento"  # after the name of the zip, until it is complete


def _zip_path():
    return os.path.join(os.path.dirname(folder()), "ollama-windows-amd64-%s.zip" % VERSION)


def download_size(key):
    """Bytes to download to translate with this model: Ollama too, if it is missing."""
    return (0 if installed() else ZIP_SIZE) + (0 if model_present(key) else MODELS[key]["gb"] * 1e9)


def _on_disk(path):
    """Bytes that a file takes on the disk (Ollama gives a file its final size before downloading it), 0 if missing."""
    size = ctypes.windll.kernel32.GetCompressedFileSizeW
    size.restype, high = ctypes.c_uint32, ctypes.c_uint32()
    low = size(ctypes.c_wchar_p(path), ctypes.byref(high))
    return 0 if low == 0xFFFFFFFF or not os.path.isfile(path) else (high.value << 32) + low


def _left_by_a_stop(key):
    """Bytes already on the disk of a model whose download was stopped: it resumes from there."""
    size, found = MODELS[key]["gb"] * 1e9, 0
    for path in glob.glob(os.path.join(glob.escape(models_folder()), "blobs", "sha256-*")):
        try:
            if abs(os.path.getsize(path) - size) < size / 10:  # (its weights: the other files are very small)
                found = max(found, _on_disk(path))
        except OSError:
            continue
    return min(found, size)


def space_needed(selected):
    """Free bytes needed to install these models: Ollama's zip and the files extracted from it, the models, a margin.
    What a download stopped halfway left on the disk is not needed again."""
    program_ = 0 if installed() else ZIP_SIZE * 3.5 - max(_on_disk(_zip_path()), _on_disk(_zip_path() + PARTIAL))
    return program_ + sum(MODELS[k]["gb"] * 1e9 - _left_by_a_stop(k) for k in selected if not model_present(k)) + 1e9


def free_space():
    """Free bytes on the disk where the local translator goes, or None if not known."""
    existing = folder()
    while not os.path.isdir(existing) and os.path.dirname(existing) != existing:
        existing = os.path.dirname(existing)  # (components/ollama does not exist yet)
    try:
        return shutil.disk_usage(existing).free
    except OSError:
        return None


def choices(chosen=None, lengths=()):
    """The models to propose for the installation, the one to prefer first: [{"key", "download" and "space" (bytes),
    "fits" (there is room for it), "seconds" (for texts of these lengths; None if they cannot be said for this PC),
    "adjusted" (they are for this PC's graphics card, not for one with 8 GB), "slow" (the graphics card is not enough
    for it)}]. chosen: the model the user chose in the menu, None if they did
    not choose. The Quality model is not proposed for a card with too little memory, unless it was chosen."""
    gb, free = video_memory(), free_space()
    first = chosen or recommended_model()[0]
    keys = [first] if any(model_present(k) for k in MODELS) else [first] + [
        k for k in (QUALITY[0], FAST[0]) if k != first]
    output = []
    for k in keys:
        slow = gb is not None and gb < THRESHOLDS.get(k, CARD_THRESHOLD)
        if slow and k in QUALITY and k != chosen:
            continue
        needed = space_needed([k])
        output.append({"key": k, "download": download_size(k), "space": needed, "slow": slow,
                       "fits": free is None or free >= needed,
                       "adjusted": partly_outside(k), "seconds": None if slow else expected_seconds(k, lengths)})
    return output


def download_description(selected):
    """Text to show BEFORE downloading (file, source, size, license)."""
    lines = []
    if not installed():
        lines.append("Ollama %s: ollama-windows-amd64.zip, %.2f GB, from github.com/ollama/ollama (official release, "
                     "MIT license, SHA-256 hash verified)" % (VERSION, ZIP_SIZE / 1e9))
    for k in selected:
        if not model_present(k):
            lines.append("%s: %s, %.1f GB, by Tencent, from huggingface.co (Apache 2.0 License)" % (
                MODELS[k]["label"], MODELS[k]["name"].split("/", 1)[-1], MODELS[k]["gb"]))
    return lines


NO_SPACE = ("Not enough space on %s: the local translator needs %d GB and %d are free. Free up some space and try "
            "again, or move PatchSmith's folder to a disk with more room.")


def install(selected, log=print):
    """Downloads (if missing) and installs Ollama and the chosen models in components/ollama. To be called only after
    the user's consent. It can be stopped: downloads resume from where they were."""
    needed, free = space_needed(selected), free_space()
    os.makedirs(folder(), exist_ok=True)
    if free is not None and free < needed:
        raise LocalError(NO_SPACE % (os.path.splitdrive(folder())[0], math.ceil(needed / 1e9), free // 1e9))
    progress.start_download((0 if installed() else ZIP_SIZE) + sum(
        MODELS[k]["gb"] * 1e9 for k in selected if not model_present(k)))
    try:
        if not installed():
            _install_program(log)
        _download_models(selected, log)
        remember()
    except (OSError, ValueError) as e:  # network, disk, unexpected response: an understandable message, not a traceback
        raise LocalError("Installation failed (%s: %s). Check your connection and try again: downloads will resume "
                         "from where they left off." % (type(e).__name__, e)) from None
    finally:
        progress.finish()
    return True


def _download_models(selected, log):
    with Server(log) as server:
        for k in selected:
            if model_present(k):
                log("  %s: Already downloaded" % MODELS[k]["label"])
                continue
            log("  Downloading %s (%.1f GB)..." % (MODELS[k]["label"], MODELS[k]["gb"]))
            parts, last = {}, -10.0
            for pull_state in server.stream("/api/pull", {"model": MODELS[k]["name"], "stream": True}):
                if "error" in pull_state:
                    raise LocalError("Model download failed: %s" % pull_state["error"])
                if pull_state.get("digest") and pull_state.get("total"):
                    arrived = pull_state.get("completed", 0)
                    if progress.current():
                        progress.current().arrived(pull_state["digest"], arrived)
                    parts[pull_state["digest"]] = (arrived, pull_state["total"])
                    done = 100 * sum(c for c, _ in parts.values()) / max(1, sum(t for _, t in parts.values()))
                    if done >= last + 10:
                        last = done
                        log("    %.0f%%" % done)
            if not _weights(k).startswith(MODELS[k]["weights"]):
                log("  ! %s: hash different from the expected one (has the model been updated?)" % MODELS[k]["name"])
            log("  %s ready." % MODELS[k]["label"])


def _install_program(log):
    zip_ = _zip_path()
    if not (os.path.exists(zip_) and os.path.getsize(zip_) == ZIP_SIZE and _sha256(zip_) == SHA256_ZIP):
        partial = zip_ + PARTIAL
        log("  Downloading Ollama %s (%.2f GB) from github.com..." % (VERSION, ZIP_SIZE / 1e9))
        for attempt in range(3):
            try:
                _download_zip(partial, log)
                break
            except LocalError:
                raise
            except OSError as e:  # network: the part already downloaded stays, it resumes from there
                if attempt == 2:
                    raise
                log("    connection lost (%s): retrying in %d seconds..."
                    % (type(e).__name__, 10 * (attempt + 1)))
                interruption.wait_for(10 * (attempt + 1))
        if os.path.getsize(partial) != ZIP_SIZE or _sha256(partial) != SHA256_ZIP:
            os.remove(partial)
            raise LocalError("The downloaded Ollama doesn't match the published hash: file discarded. Update "
                             "PatchSmith or try again later.")
        os.replace(partial, zip_)
    if progress.current():
        progress.current().arrived("ollama", ZIP_SIZE)
    _extract(zip_, os.path.join(folder(), VERSION))
    os.remove(zip_)
    log("  Ollama %s installed in %s" % (VERSION, os.path.join(folder(), VERSION)))


def _download_zip(partial, log):
    """Downloads the zip into 'partial', resuming from where it was (Range request) if a part is already there."""
    already = os.path.getsize(partial) if os.path.exists(partial) else 0
    if already >= ZIP_SIZE:
        return
    http_headers = {"User-Agent": "PatchSmith (local translator installation)"}
    if already:
        http_headers["Range"] = "bytes=%d-" % already
    with urllib.request.urlopen(urllib.request.Request(ZIP_URL, headers=http_headers), timeout=60,
                                context=https_context()) as r:
        if already and r.status != 206:  # the server does not resume: start again from zero
            already = 0
        if already:
            log("    resuming from %.0f%%" % (100 * already / ZIP_SIZE))
        read_items, next_mark = already, (already // (ZIP_SIZE // 10) + 1) * (ZIP_SIZE // 10)
        if progress.current():
            progress.current().arrived("ollama", already)
        with open(partial, "ab" if already else "wb") as f:
            for block in iter(lambda: r.read(1 << 20), b""):
                interruption.check()  # Stop: the downloaded part stays for next time
                f.write(block)
                read_items += len(block)
                if progress.current():
                    progress.current().arrived("ollama", read_items)
                if read_items > ZIP_SIZE + 1024:
                    f.close()
                    os.remove(partial)
                    raise LocalError("The downloaded file is larger than expected: download aborted.")
                if read_items >= next_mark:
                    log("    %.0f%%" % (100 * read_items / ZIP_SIZE))
                    next_mark += ZIP_SIZE // 10


def _extract(zip_, dest_lang):
    """Extracts the zip into a temporary folder checking every path, then renames it: never files out of place."""
    temp_path = dest_lang + ".tmp"
    shutil.rmtree(temp_path, ignore_errors=True)
    os.makedirs(temp_path)
    root = os.path.realpath(temp_path)
    with zipfile.ZipFile(zip_) as z:
        for entry in z.infolist():
            name = entry.filename.replace("\\", "/")
            path = os.path.realpath(os.path.join(temp_path, name))
            if name.startswith("/") or ":" in name or ".." in name.split("/") or \
                    not (path == root or path.startswith(root + os.sep)):
                shutil.rmtree(temp_path, ignore_errors=True)
                raise LocalError("The Ollama zip contains an insecure path (%s): installation cancelled."
                                   % name)
        z.extractall(temp_path)
    if not os.path.isfile(os.path.join(temp_path, "ollama.exe")) or \
            not os.path.isdir(os.path.join(temp_path, "lib", "ollama")):
        shutil.rmtree(temp_path, ignore_errors=True)
        raise LocalError("The Ollama zip file does not contain the expected program: installation cancelled.")
    try:
        if os.path.exists(dest_lang):  # damaged installation (e.g. ollama.exe removed by the antivirus): redo it
            old_copy = dest_lang + ".vecchia"
            shutil.rmtree(old_copy, ignore_errors=True)
            os.replace(dest_lang, old_copy)
            shutil.rmtree(old_copy, ignore_errors=True)
        os.replace(temp_path, dest_lang)
    except OSError as e:
        shutil.rmtree(temp_path, ignore_errors=True)
        raise LocalError("I can't replace the folder %s (%s): close the programs that are using it, or delete it by "
                         "hand, and try again." % (dest_lang, e)) from None
