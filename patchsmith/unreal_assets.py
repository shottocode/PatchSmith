"""The texts written in the cooked assets of an Unreal game (.uasset/.uexp of the paks, packages of the IoStore
containers), only read.

A text of Unreal (FText) keeps its namespace, its key and the source text; while playing the engine looks the first two
up in the loaded .locres and shows the translation it finds there, if it was made for that same source text (a hash
says so). So it is enough to know the three of them: the asset itself is never changed (see unreal_texts).

They are recognized from the way they are written, without knowing the properties of the game's classes (which the
cooked files of Unreal 5 do not describe):
- a text of a property or of a table: flags (4 bytes), kind of history 0 (1 byte), namespace, key, source;
- a text written in a Blueprint graph (bytecode): EX_TextConst 0x29, 1 (localized), then source, key and namespace,
  each one a constant string (0x1F, 0x34 in UTF-16);
- a string table: namespace, number of entries, then key and source of each one.
Three strings in a row whose lengths and terminators all agree do not come up by chance; if they are something else,
the .locres just gets an entry that nobody asks for.
"""
import re
import struct

MAX_TEXT, MAX_KEY = 20000, 512
# assets made of numbers, images and sounds: they can be huge and hold no text
_NO_TEXT_WORDS = frozenset("""Texture2D TextureCube VolumeTexture Texture2DArray TextureCubeArray LightMapTexture2D
    ShadowMapTexture2D TextureRenderTarget2D TextureRenderTargetCube VirtualTexture2D VirtualTextureBuilder StaticMesh
    SkeletalMesh Skeleton PhysicsAsset AnimSequence AnimMontage AnimComposite AnimStreamable BlendSpace BlendSpace1D
    AimOffsetBlendSpace AimOffsetBlendSpace1D PoseAsset SoundWave SoundCue SoundClass SoundMix SoundSubmix
    AkAudioEvent AkAudioBank AkMediaAsset Material MaterialInstanceConstant MaterialFunction
    MaterialParameterCollection ParticleSystem NiagaraSystem NiagaraEmitter NiagaraScript NiagaraParameterCollection
    CurveFloat CurveVector CurveLinearColor CurveLinearColorAtlas FontFace GroomAsset GroomBindingAsset GroomCache
    GeometryCache GeometryCollection MapBuildDataRegistry PhysicalMaterial LandscapeLayerInfoObject SubsurfaceProfile
    StaticMeshDescription PaperSprite PaperFlipbook MaterialFunctionMaterialLayer
    MaterialFunctionMaterialLayerBlend""".split())
ENUM = "UserDefinedEnum"

_ANSI = rb"[\x02-\xff][\x00-\x0f]\x00\x00[\x20-\x7e]+\x00"
_WIDE = rb"[\x00-\xfe][\xfc-\xff]\xff\xff"
# the first text of a text with a history: after its flags, the kind of history and perhaps an empty namespace
_TEXT = re.compile(rb"\x00\x00\x00\x00(\x01\x00\x00\x00\x00)?(?=" + _ANSI + rb"|" + _WIDE + rb")", re.S)
_GUID = re.compile(r"[0-9A-F]{32}")
# a text without namespace and key: kind of history -1, "it has a text" (4 bytes), the text
_FIXED = re.compile(rb"\x00\x00\x00\xff\x01\x00\x00\x00"
                    rb"(?=[\x02-\xff][\x00-\x4f]\x00\x00|[\x00-\xfe][\xb0-\xff]\xff\xff)", re.S)
_CODE = re.compile(rb"\x29\x01(?=[\x1f\x34])")
# a sentence written as a plain string: after its length (4 bytes, the last two are 0), up to its terminator
_SENTENCE = re.compile(rb"\x00\x00([A-Z\"'][\x20-\x7e]{14,1000}[.!?]\"?)\x00")
_CONTROLS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd-\uffff]")


def _string(data, pos, longest):
    """(FString at pos, position after it), or (None, pos) if there is none that makes sense."""
    if pos + 4 > len(data):
        return None, pos
    n = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    if n == 0:
        return "", pos
    size = n if n > 0 else -2 * n
    if not 0 < size <= 2 * longest or pos + size > len(data):
        return None, pos
    raw = data[pos:pos + size]
    try:
        if n > 0:
            text, end = raw[:-1].decode("ascii"), raw[-1:]
        else:
            text, end = raw[:-2].decode("utf-16-le"), raw[-2:]
    except UnicodeDecodeError:
        return None, pos
    if end.strip(b"\x00") or _CONTROLS.search(text):
        return None, pos
    return text, pos + size


def _constant(data, pos):
    """(constant string of the bytecode at pos, position after it), or (None, pos)."""
    if data[pos:pos + 1] == b"\x1f":
        end = data.find(b"\x00", pos + 1, pos + 1 + MAX_TEXT)
        if end >= 0:
            text = data[pos + 1:end].decode("latin-1")
            return (None, pos) if _CONTROLS.search(text) else (text, end + 1)
    elif data[pos:pos + 1] == b"\x34":
        end = pos + 1
        while data[end:end + 2] not in (b"\x00\x00", b"", b"\x00") and end - pos < 2 * MAX_TEXT:
            end += 2
        try:
            text = data[pos + 1:end].decode("utf-16-le")
        except UnicodeDecodeError:
            return None, pos
        if data[end:end + 2] == b"\x00\x00" and not _CONTROLS.search(text):
            return text, end + 2
    return None, pos


def _flags(data, end):
    """True if the 5 bytes before 'end' can be the flags of a text (a small number) and its kind of history, 0."""
    return end >= 5 and data[end - 4:end] == b"\x00\x00\x00\x00" and data[end - 5] <= 0x1F


def _property(data, m):
    """(namespace, key, source) of the text whose first string is after the match m of _TEXT, or None."""
    first, pos = _string(data, m.end(), MAX_KEY)
    second, pos = _string(data, pos, MAX_TEXT) if first else (None, pos)
    if not second:
        return None
    if m.group(1):  # an empty namespace, written with its terminator
        return ("", first, second) if _flags(data, m.start() + 4) else None
    no_namespace = data[m.end() - 4:m.end()] == b"\x00\x00\x00\x00" and _flags(data, m.end() - 4)
    if _flags(data, m.end()) and len(second) <= MAX_KEY and not (no_namespace and _GUID.fullmatch(first)):
        third = _string(data, pos, MAX_TEXT)[0]
        if third:
            return first, second, third
    return ("", first, second) if no_namespace else None


def texts(data):
    """([(namespace, key, source)], [sources without a key]) of the texts in the data of an asset, in the order they
    are written. Those of the second list cannot be translated through a .locres."""
    found, fixed = [], []
    for m in _TEXT.finditer(data):
        text = _property(data, m)
        if text:
            found.append(text)
    for m in _CODE.finditer(data):
        source, pos = _constant(data, m.end())
        key, pos = _constant(data, pos) if source else (None, pos)
        namespace = _constant(data, pos)[0] if key else None
        if namespace is not None and len(key) <= MAX_KEY and len(namespace) <= MAX_KEY:
            found.append((namespace, key, source))
    for m in _FIXED.finditer(data):
        source = _string(data, m.end(), MAX_TEXT)[0]
        if source:
            fixed.append(source)
    return found, fixed


def sentences(data):
    """The strings of an asset that are surely sentences (in the Latin alphabet), whether they are texts or not: from
    these it is clear if a game keeps its words as plain strings, which Unreal does not translate."""
    return {m.group(1).decode("ascii") for m in _SENTENCE.finditer(data)
            if m.start() >= 2 and int.from_bytes(data[m.start() - 2:m.start()], "little") == len(m.group(1)) + 1
            and m.group(1).count(b" ") >= 3}


def string_table(data):
    """[(namespace, key, source)] of a string table (class StringTable), [] if none is found."""
    for start in range(min(len(data), 4096)):  # after the header of the package and the (few) properties
        namespace, pos = _string(data, start, MAX_KEY)
        if not namespace or pos + 4 > len(data):
            continue
        count = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        if not 0 < count <= (len(data) - pos) // 8:
            continue
        found = []
        for _ in range(count):
            key, pos = _string(data, pos, MAX_KEY)
            source, pos = _string(data, pos, 10 * MAX_TEXT) if key is not None else (None, pos)
            if source is None:
                break
            found.append((namespace, key, source))
        if len(found) == count:
            return [x for x in found if x[1] and x[2]]
    return []


# --- what is in a package ---------------------------------------------------------------------------------------------

def _cooked_names(data, offset, count):
    names, pos = [], offset
    for _ in range(count):
        n = struct.unpack_from("<i", data, pos)[0]
        size = n if n >= 0 else -2 * n
        pos += 4
        if pos + size > len(data):
            raise IndexError
        names.append(data[pos:pos + size - 1].decode("latin-1") if n > 0
                     else data[pos:pos + size - 2].decode("utf-16-le", "replace"))
        pos += size + 4  # (+ two hashes)
    return names


def uasset_classes(data):
    """The names of the classes of the objects in a .uasset/.umap, or None if its header is not understood. The
    versions of Unreal add fields here and there and a cooked file does not say its own: the tables of imports and
    exports are recognized by the numbers that must agree with each other."""
    try:
        # the "folder name" of cooked packages: "None" or, from Unreal 5.1, the name of the package (it comes after the
        # size of the header)
        start = next((at for at in (28, 32) if data[at + 4:at + 5] == b"/"
                      and struct.unpack_from("<i", data, at - 4)[0] == len(data)), None)
        if start is None:
            start = data.index(b"\x05\x00\x00\x00None\x00", 0, 8192)
        fields = struct.unpack_from("<20i", data, start + 4 + struct.unpack_from("<i", data, start)[0] + 4)
        # (after the package flags)
        names_count, names_at = fields[:2]
        for i in range(2, 10):
            exports, exports_at, imports, imports_at = fields[i:i + 4]
            if not (0 < exports < 1 << 20 and 0 < imports < 1 << 20 and names_at < imports_at < exports_at < len(data)):
                continue
            wide = (exports_at - imports_at) // imports
            after = min((x for x in fields[i + 4:i + 11] if x > exports_at and not (x - exports_at) % exports
                         and 64 <= (x - exports_at) // exports <= 160), default=0)
            if not 28 <= wide <= 44 or not after:
                continue
            names = _cooked_names(data, names_at, names_count)
            size, classes = (after - exports_at) // exports, set()
            for k in range(exports):
                index = struct.unpack_from("<i", data, exports_at + k * size)[0]
                if index < 0:
                    classes.add(names[struct.unpack_from("<i", data, imports_at + (-index - 1) * wide + 20)[0]])
            return classes
    except (struct.error, IndexError, ValueError):
        pass
    return None


def may_have_texts(classes, name=""):
    """False for the assets of images, meshes, sounds... (classes: see uasset_classes and
    unreal_iostore.package_classes; None if not known). A map can hold any object: always True."""
    return classes is None or name.endswith(".umap") or not classes & _NO_TEXT_WORDS
