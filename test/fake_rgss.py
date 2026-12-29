"""Fake games of RPG Maker XP, VX and VX Ace: data files written in Ruby's Marshal format by a small writer of its own
(it does not use PatchSmith's), as the editor of each version writes them. No real game.

Usage from the tests: fake_rgss.game(folder, "XP" | "VX" | "VX Ace", {file: value or bytes}) and
fake_rgss.dump(value, ace).
"""
import os
import struct
import zlib

EXTENSIONS = {"XP": ".rxdata", "VX": ".rvdata", "VX Ace": ".rvdata2"}


class Obj:
    """A Ruby object: its class and its variables, without their @."""

    def __init__(self, name, /, **values):
        self.name, self.values = name, values


class Dumped:
    """An object written by its own _dump (Table, Color, Tone)."""

    def __init__(self, name, data):
        self.name, self.data = name, data


def dump(value, ace=True):
    """The bytes Ruby writes. str: UTF-8 text (marked as such by VX Ace); bytes: a string without an encoding; the same
    Python object met twice is written as a link."""
    output, symbols, objects = [b"\x04\x08"], {}, {}

    def number(n):
        if n == 0:
            return b"\0"
        if -124 < n < 123:
            return struct.pack("b", n + 5 if n > 0 else n - 5)
        size = next(s for s in (1, 2, 3, 4) if (n < 1 << 8 * s if n > 0 else n >= -(1 << 8 * s)))
        return struct.pack("b", size if n > 0 else -size) + struct.pack("<q", n)[:size]

    def symbol(name):
        if name in symbols:
            output.append(b";" + number(symbols[name]))
        else:
            symbols[name] = len(symbols)
            output.append(b":" + number(len(name)) + name.encode("ascii"))

    def write(v):
        if v is None or v is True or v is False:
            output.append(b"0" if v is None else b"T" if v else b"F")
        elif isinstance(v, int):
            output.append(b"i" + number(v))
        elif id(v) in objects:
            output.append(b"@" + number(objects[id(v)][0]))
        elif isinstance(v, Dumped):
            output.append(b"u")
            symbol(v.name)
            output.append(number(len(v.data)) + v.data)
            objects[id(v)] = len(objects), v
        else:
            objects[id(v)] = len(objects), v  # (kept: an id must not be used again)
            if isinstance(v, (str, bytes)):
                raw = v if isinstance(v, bytes) else v.encode("utf-8")
                marked = ace and isinstance(v, str)
                output.append((b"I\"" if marked else b"\"") + number(len(raw)) + raw + (number(1) if marked else b""))
                if marked:
                    symbol("E")
                    output.append(b"T")
            elif isinstance(v, float):
                raw = repr(float(v)).encode("ascii")
                output.append(b"f" + number(len(raw)) + raw)
            elif isinstance(v, list):
                output.append(b"[" + number(len(v)))
                for x in v:
                    write(x)
            elif isinstance(v, dict):
                output.append(b"{" + number(len(v)))
                for k, x in v.items():
                    write(k)
                    write(x)
            else:
                output.append(b"o")
                symbol(v.name)
                output.append(number(len(v.values)))
                for k, x in v.values.items():
                    symbol("@" + k)
                    write(x)
    write(value)
    return b"".join(output)


# --- the pieces of a game --------------------------------------------------------------------------------------------

def table(*sizes):
    n = 1
    for s in sizes:
        n *= s
    return Dumped("Table", struct.pack("<5i", len(sizes), *(list(sizes) + [1, 1])[:3], n) + b"\x30\x01" * n)


class Text(str):
    """A string of its own: Python would use the same object for two equal strings, Ruby does not."""


def own(value):
    return Text(value) if isinstance(value, str) else value


def command(code, *parameters, indent=0):
    return Obj("RPG::EventCommand", code=code, indent=indent, parameters=[own(p) for p in parameters])


def message(version, *lines, face="", indent=0):
    """A message as each version writes it: the first line of XP is in the command 101."""
    if version == "XP":
        return [command(101 if i == 0 else 401, x, indent=indent) for i, x in enumerate(lines)]
    return [command(101, face, 0, 0, 2, indent=indent)] + [command(401, x, indent=indent) for x in lines]


def scripts(sources):
    """The file of the scripts: [(number, name, source compressed)]."""
    return [[1000 + i, name.encode("utf-8"), zlib.compress(source.encode("utf-8"))]
            for i, (name, source) in enumerate(sources)]


def audio(name):
    return Obj("RPG::AudioFile", name=Text(name), volume=80, pitch=100)


def event(number, name, commands):
    condition = Obj("RPG::Event::Page::Condition", switch1_valid=False, self_switch_ch=Text("A"), variable_value=0)
    graphic = Obj("RPG::Event::Page::Graphic", tile_id=0, character_name=Text("People One"), direction=2)
    route = Obj("RPG::MoveRoute", repeat=True, skippable=False, list=[Obj("RPG::MoveCommand", code=0, parameters=[])])
    page = Obj("RPG::Event::Page", condition=condition, graphic=graphic, move_type=0, move_route=route, trigger=0,
               list=commands + [command(0)])
    return Obj("RPG::Event", id=number, name=Text(name), x=5, y=6, pages=[page])


def game_map(version, events, name=""):
    values = {"tileset_id": 1, "width": 20, "height": 15, "autoplay_bgm": True, "bgm": audio("Sad Town"),
              "encounter_list": [], "encounter_step": 30, "data": table(20, 15, 3), "events": events}
    if version == "VX Ace":
        values = dict({"display_name": Text(name), "note": Text("<Weather: Heavy Rain>"),
                       "parallax_name": Text("Blue Sky")}, **values)
    return Obj("RPG::Map", **values)


def record(kind, number, name, description=None, **others):
    values = {"id": number, "name": own(name)}
    if description is not None:
        values["description"] = own(description)
    return Obj("RPG::" + kind, **dict(values, **{k: own(v) for k, v in others.items()}))


def game(folder, version, files=(), ini="", program="Game.exe"):
    """Writes a game. files: {"Data/Items" or a whole name: value, or bytes as they are}."""
    ending = EXTENSIONS[version]
    library = {"XP": "RGSS102E.dll", "VX": "RGSS202E.dll", "VX Ace": "System\\RGSS301.dll"}[version]
    output = {program: b"MZ" + b"\0" * 200, library.replace("\\", "/"): b"MZ", "Game.ini": (
        "[Game]\r\nLibrary=%s\r\nScripts=Data\\Scripts%s\r\nTitle=Harbor Tales\r\n%s" % (library, ending, ini)
        ).encode("ascii")}
    for name, value in dict(files).items():
        name = name if "." in name.rsplit("/", 1)[-1] else name + ending
        output[name] = value if isinstance(value, bytes) else dump(value, version == "VX Ace")
    for name, data in output.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
