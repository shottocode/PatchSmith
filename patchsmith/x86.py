"""Reads the machine code of a program (x64, and the length of the instructions of x86): only what is needed to follow
where a value goes (standard library only).

read() gives the instructions of a piece of code as short tuples. Those that move addresses and values between
registers and memory are told apart; of the others only the register they change is kept, or nothing at all.

  (LOAD, register, memory, bytes)      register = [memory]
  (STORE, memory, register, bytes)     [memory] = register
  (STORE_NUMBER, memory, number, bytes)
  (LEA, register, memory)              register = address of the memory
  (MOVE, register, register)           register = register (KEEP: the same, with the smaller sizes extended)
  (NUMBER, register, number)           register = number
  (ADD, register, number)              register += number
  (SUM, register, register, sign)      register += register * sign (1 or -1)
  (TIMES, register, register, number)  register = register * number
  (EITHER, register, register or memory, bytes)   register = itself or the other one, depending on a check
  (LOST, register[, memory])           register = something else
  (SPOILED, register, register or memory or None)   register = something made of itself and of the other one
  (USED, memory)                       a memory is used for something else, e.g. it is compared with a number
  (TESTED, register)                   the register is compared with a number, or with itself
  (PUSH, register or None), (POP, register or None)
  (LOAD16, x, memory, bytes), (STORE16, memory, x, bytes), (MOVE16, x, x), (LOST16, x[, memory])   for xmm
  (TAKE16, register, x), (PUT16, x, register)   register = the first 8 bytes of x, and the opposite
  (COPY, bytes, repeated)              memory goes from the address in RSI to the one in RDI (RCX times, if repeated)
  (SPOILED16, x, x or memory)          the other one goes after the first 8 bytes of x
  (CALL, address or None), (JUMP, address or None), (BRANCH, address), (END,)
  (JUMP, None, True)                   a jump to one of many places, e.g. those of a table

A memory is (base register, index register, number): NONE for a register that is not there, and base ADDRESS when the
number is already the address (relative to the position of the code, or absolute in x86).
"""
import struct

LOAD, STORE, STORE_NUMBER, LEA, MOVE, KEEP, NUMBER, ADD, LOST, TESTED, PUSH, POP, LOAD16, STORE16, MOVE16, LOST16, \
    TAKE16, CALL, JUMP, BRANCH, END, SUM, TIMES, EITHER, SPOILED, PUT16, SPOILED16, COPY, USED = range(29)
NONE, ADDRESS = -1, -2
RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI, R8, R9 = range(10)


class UnknownInstruction(ValueError):
    """An instruction that this reader does not know."""


def _table(ranges):
    output = bytearray(256)
    for value, codes in ranges.items():
        for c in codes:
            output[c] = value
    return bytes(output)


def _codes(text):
    """'00-03 63' -> the numbers from 0 to 3 and 0x63."""
    output = []
    for piece in text.split():
        first, _, last = piece.partition("-")
        output += range(int(first, 16), int(last or first, 16) + 1)
    return output


# what follows the operation: 1 = the ModRM byte; 2 = a number of 1 byte; 4 = a number of 4 bytes (2 with the prefix
# 66); 8 = a number of 2 bytes; 16 = of 3 bytes; 32 = the operation does not exist (in x64)
_ONE = [0] * 256
_ONE_WORDS = ((1, "00-03 08-0B 10-13 18-1B 20-23 28-2B 30-33 38-3B 62-63 69 6B 80-8F C0-C1 C4-C7 D0-D3 D8-DF F6-F7 "
                  "FE-FF"),
              (2, "04 0C 14 1C 24 2C 34 3C 6A 6B 70-7F 80 82-83 A8 B0-B7 C0-C1 C6 CD D4-D5 E0-E7 EB"),
              (4, "05 0D 15 1D 25 2D 35 3D 68-69 81 A9 B8-BF C7 E8-E9"), (8, "C2 CA"), (16, "C8"),
              (32, "06-07 0E 16-17 1E-1F 27 2F 37 3F 60-62 82 9A C4-C5 CE D4-D6 EA"))
for _value, _text in _ONE_WORDS:
    for _c in _codes(_text):
        _ONE[_c] |= _value
_ONE = bytes(_ONE)
_TWO_WORDS = {1: "00-03 0D 10-2F 40-6F 74-76 78-79 7C-7F 90-9F A3 A5 AB AD-B9 BB-C1 C3 C7 D0-FF",
              3: "70-73 A4 AC BA C2 C4-C6", 4: "80-8F", 32: "04 0A 0C 0E-0F 24-27 36 39 3B-3F 7A-7B A6-A7"}
_TWO = _table({_value: _codes(_text) for _value, _text in _TWO_WORDS.items()})
# the operations of two bytes that write a general register, given by the "reg" part of ModRM
_WRITE_WORDS = "02-03 2C-2D 40-50 AF B8 BC-BD C5 D7"
_ARITHMETIC_WORDS = "01 03 09 0B 11 13 19 1B 21 23 29 2B 31 33"
_TWO_REGISTER, _ARITHMETIC = frozenset(_codes(_WRITE_WORDS)), frozenset(_codes(_ARITHMETIC_WORDS))


def read(code, start, end, address=0, bits=64):
    """The instructions of code[start:end] as [(position, position after it, tuple or None)], and the positions of the
    tables of addresses that they read (those of a "switch"): they are not instructions, and those between start and end
    are where the instructions end. address: that of code[0]. UnknownInstruction if one is not known or goes past the
    end."""
    output, tables = [], set()
    add = output.append
    x64 = bits == 64
    whole = 8 if x64 else 4
    i32 = struct.Struct("<i").unpack_from
    p = start
    try:
        while p < end:
            q, size16, repeat, segment, rex = p, False, 0, False, 0
            op = code[q]
            while op in b"\x66\xf2\xf3\xf0\x2e\x36\x3e\x26\x64\x65":
                if op == 0x66:
                    size16 = True
                elif op == 0xF2 or op == 0xF3:
                    repeat = op
                elif op == 0x64 or op == 0x65:
                    segment = True
                q += 1
                op = code[q]
            if x64 and op & 0xF0 == 0x40:
                rex = op
                q += 1
                op = code[q]
            q += 1
            number_bytes, table = 0, 1
            if op == 0x0F:
                op = code[q]
                q += 1
                if op == 0x38 or op == 0x3A:
                    table = 3 if op == 0x3A else 4
                    op = code[q]
                    q += 1
                    kind = 3 if table == 3 else 1
                else:
                    table, kind = 2, _TWO[op]
            elif op in (0xC4, 0xC5, 0x62) and (x64 or code[q] >= 0xC0):  # AVX
                p, rex, table, op, q = _avx(code, p, op, q)
                kind = 3 if table == 3 or (table == 2 and _TWO[op] & 2) else 0 if op == 0x77 and table == 2 else 1
                table = 5
            else:
                kind = _ONE[op]
            if kind & 32 and (x64 or table != 1):
                raise UnknownInstruction("%02X" % op)
            memory = None
            if kind & 1:
                modrm = code[q]
                q += 1
                mod, reg, rm = modrm >> 6, modrm >> 3 & 7 | (rex & 4) << 1, modrm & 7
                if mod == 3:
                    rm |= (rex & 1) << 3
                else:
                    base, index, number, relative = rm | (rex & 1) << 3, NONE, 0, False
                    if rm == 4:
                        sib = code[q]
                        q += 1
                        base = sib & 7 | (rex & 1) << 3
                        index = sib >> 3 & 7 | (rex & 2) << 2
                        if index == 4:
                            index = NONE
                        if sib & 7 == 5 and mod == 0:
                            base = ADDRESS
                            number = i32(code, q)[0]
                            q += 4
                    elif rm == 5 and mod == 0:
                        relative, base = x64, ADDRESS
                        number = i32(code, q)[0]
                        q += 4
                    if mod == 1:
                        number = code[q] - 256 if code[q] > 127 else code[q]
                        q += 1
                    elif mod == 2:
                        number = i32(code, q)[0]
                        q += 4
                if table == 1 and op in (0xF6, 0xF7) and reg & 7 < 2:
                    number_bytes = 1 if op == 0xF6 else 2 if size16 else 4
            if kind & 2:
                number_bytes = 1
            elif kind & 4:
                number_bytes = 8 if table == 1 and 0xB8 <= op <= 0xBF and rex & 8 else \
                    2 if size16 and table == 1 and op not in (0xE8, 0xE9) else 4
            elif kind & 8:
                number_bytes = 2
            elif kind & 16:
                number_bytes = 3
            elif table == 1 and 0xA0 <= op <= 0xA3:
                number_bytes = whole
            after = q + number_bytes
            if after > end:
                raise UnknownInstruction(end)
            if kind & 1 and mod != 3:
                memory = (base, index, number + address + after if relative else number)
                if index >= 0 and base >= 0 and 0 < number - address < len(code):
                    tables.add(number - address)
                    if start < number - address < end:
                        end = number - address
            what = _meaning(code, q, after, address, table, op, rex, size16, repeat, segment, kind, memory,
                            reg if kind & 1 else 0, rm if kind & 1 else 0, number_bytes, whole)
            if kind & 1 and mod != 3 and base >= 0 and base != RSP:
                what = _reading(what, memory)
            add((p, after, what))
            p = after
    except (IndexError, struct.error):
        raise UnknownInstruction(end) from None
    return output, sorted(tables)


def _reading(what, memory):
    """An instruction that uses a memory, with that memory also where its value does not matter."""
    if what is None:
        return USED, memory
    if what[0] == LOST or what[0] == LOST16:
        return what[0], what[1], memory
    return (SPOILED, what[1], memory) if what[0] == SPOILED and what[2] is None else what


def _avx(code, p, op, q):
    """The prefix of the AVX instructions: (start, the bits of REX, table, operation, position of ModRM)."""
    if op == 0xC5:
        return p, (~code[q] >> 5 & 4), 2, code[q + 1], q + 2
    first = code[q]
    rex = ~first >> 5 & 7
    if op == 0xC4:
        return p, rex, {1: 2, 2: 4, 3: 3}.get(first & 31, 4), code[q + 2], q + 3
    raise UnknownInstruction("62")


def _signed(code, q, after):
    return int.from_bytes(code[q:after], "little", signed=True)


def _meaning(code, q, after, address, table, op, rex, size16, repeat, segment, kind, memory, reg, rm, number_bytes,
             whole):
    """The tuple of an instruction already read, or None if it does not matter."""
    wide = whole if rex & 8 or whole == 4 else 4
    if size16:
        wide = 2
    if table == 1:
        if op == 0x8B:
            if memory is None:
                return (MOVE, reg, rm) if wide == whole else (KEEP, reg, rm)
            return (LOST, reg) if segment else (LOAD, reg, memory, wide)
        if op == 0x89:
            if memory is None:
                return (MOVE, rm, reg) if wide == whole else (KEEP, rm, reg)
            return None if segment else (STORE, memory, reg, wide)
        if op == 0x8D:
            if memory is None:
                raise UnknownInstruction("8D")
            return LEA, reg, memory
        if op == 0xE8:
            return CALL, address + after + _signed(code, q, after)
        if op == 0xE9 or op == 0xEB:
            return JUMP, address + after + _signed(code, q, after)
        if 0x70 <= op <= 0x7F or 0xE0 <= op <= 0xE3:
            return BRANCH, address + after + _signed(code, q, after)
        if op in (0x84, 0x85):
            return (TESTED, rm) if memory is None and reg == rm else None
        if 0xB8 <= op <= 0xBF:
            return NUMBER, op & 7 | (rex & 1) << 3, _signed(code, q, after)
        if 0xB0 <= op <= 0xB7:
            return LOST, (op & 7 | (rex & 1) << 3) if rex or op < 0xB4 else op & 3
        if op == 0xC7:
            number = _signed(code, q, after)
            return (NUMBER, rm, number) if memory is None else (STORE_NUMBER, memory, number, wide)
        if 0x50 <= op <= 0x57:
            return PUSH, op & 7 | (rex & 1) << 3
        if 0x58 <= op <= 0x5F:
            return POP, op & 7 | (rex & 1) << 3
        if op in (0x68, 0x6A):
            return PUSH, None
        if op in (0x80, 0x81, 0x83):
            if memory is not None:
                return None
            if reg & 7 == 7:
                return TESTED, rm
            if op != 0x80 and wide == whole and reg & 7 in (0, 5):
                number = _signed(code, q, after)
                return ADD, rm, number if reg & 7 == 0 else -number
            return (SPOILED, rm, None) if op == 0x80 or wide == whole else (LOST, rm)
        if op in (0x31, 0x33) and memory is None and reg == rm:
            return NUMBER, rm, 0
        if op in (0x01, 0x03, 0x29, 0x2B) and memory is None and wide == whole:
            return SUM, reg if op & 2 else rm, rm if op & 2 else reg, 1 if op < 0x10 else -1
        if op in _ARITHMETIC:
            if wide < whole:  # (half an address is not one any more)
                return (LOST, reg) if op & 2 else (LOST, rm) if memory is None else None
            if memory is not None:
                return (SPOILED, reg, None) if op & 2 else None
            return (SPOILED, reg, rm) if op & 2 else (SPOILED, rm, reg)
        if op == 0x63 and whole == 8:
            return (KEEP, reg, rm) if memory is None else (LOAD, reg, memory, 4)
        if op in (0x69, 0x6B):
            return (TIMES, reg, rm, _signed(code, q, after)) if memory is None and wide == whole else (LOST, reg)
        if op in (0xC3, 0xC2, 0xCB, 0xCA, 0xCC, 0xF4):
            return (END,)
        if op == 0xFF:
            what = reg & 7
            if what == 2 or what == 3:
                return CALL, None
            if what == 4 or what == 5:
                return (JUMP, None, True) if memory is None or memory[1] >= 0 else (JUMP, None)
            if what == 6:
                return PUSH, None
            return (SPOILED, rm, None) if memory is None else None
        if op in (0x28, 0x2A, 0x30, 0x32) and reg == rm and memory is None:
            return LOST, rm
        if op in (0xC0, 0xC1, 0xD0, 0xD1, 0xD2, 0xD3, 0xFE, 0x00, 0x08, 0x10, 0x18, 0x20, 0x28, 0x30):
            return (LOST if wide < whole and op in (0xC1, 0xD1, 0xD3) else SPOILED, rm, None) if memory is None \
                else None
        if op in (0x8F, 0x88, 0xC6):
            return (LOST, rm) if memory is None else None
        if op == 0x8A:
            return (LOST, reg) if memory is None else (LOAD, reg, memory, 1)
        if op in (0x02, 0x0A, 0x12, 0x1A, 0x22, 0x2A, 0x32):
            return SPOILED, reg, None
        if op in (0xF6, 0xF7):
            return (SPOILED, rm, None) if memory is None and reg & 7 in (2, 3) else \
                (SPOILED, RAX, None) if reg & 7 > 3 else None
        if op in (0x86, 0x87) or op == 0x90 and rex & 1 or 0x90 < op <= 0x97:  # two registers change place
            if memory is None:
                raise UnknownInstruction("%02X" % op)
            return SPOILED, reg, None
        if op in (0xA4, 0xA5):
            return COPY, 1 if op == 0xA4 else wide, bool(repeat)
        if op in (0xAA, 0xAB):  # (it only puts the same number many times)
            return LOST, RDI
        if op == 0x98:
            return KEEP, RAX, RAX
        if op in (0x04, 0x05, 0x0C, 0x0D, 0x14, 0x15, 0x1C, 0x1D, 0x24, 0x25, 0x2C, 0x2D, 0x34, 0x35):
            return SPOILED, RAX, None
        if op in (0xA0, 0xA1, 0xAC, 0xAD):
            return LOST, RAX
        if op == 0x99:
            return LOST, RDX
        if op in (0x3C, 0x3D):
            return TESTED, RAX
        if 0x40 <= op <= 0x4F:  # (x86 only)
            return ADD, op & 7, 1 if op < 0x48 else -1
        return None
    if table == 2:
        if 0x80 <= op <= 0x8F:
            return BRANCH, address + after + _signed(code, q, after)
        if op in (0x10, 0x28, 0x6F) and (op != 0x10 or repeat == 0) and (op != 0x6F or size16 or repeat):
            return (MOVE16, reg, rm) if memory is None else (LOAD16, reg, memory, 16)
        if op in (0x11, 0x29, 0x7F) and (op != 0x11 or repeat == 0) and (op != 0x7F or size16 or repeat):
            return (MOVE16, rm, reg) if memory is None else (STORE16, memory, reg, 16)
        if op in (0x10, 0x12, 0x7E) and repeat != (0 if op == 0x7E else 0xF3) and (memory or op != 0x12):
            return (MOVE16, reg, rm) if memory is None else (LOAD16, reg, memory, 8)  # (the first half is the value)
        if op in (0x11, 0x13, 0xD6) and repeat != 0xF3:
            return (MOVE16, rm, reg) if memory is None else (STORE16, memory, reg, 8)
        if op in (0x2B, 0xE7) and memory is not None:
            return STORE16, memory, reg, 16
        if op == 0x7E and size16:
            if not rex & 8:
                return (LOST, rm) if memory is None else None
            return (TAKE16, rm, reg) if memory is None else (STORE16, memory, reg, 8)
        if op == 0x6E and size16 and rex & 8:
            return (PUT16, reg, rm) if memory is None else (LOAD16, reg, memory, 8)
        if op == 0x6E and size16:
            return LOST16, reg
        if op in (0x6C, 0x14, 0x16) and (size16 or op == 0x16):
            return SPOILED16, reg, rm if memory is None else memory
        if op == 0x70 and size16:
            return (MOVE16, reg, rm) if memory is None else (LOAD16, reg, memory, 16)
        if op in (0xB6, 0xB7, 0xBE, 0xBF):
            return (KEEP, reg, rm) if memory is None else (LOAD, reg, memory, 1)
        if 0x40 <= op <= 0x4F:
            return EITHER, reg, rm if memory is None else memory, wide
        if op in _TWO_REGISTER:
            return (SPOILED, reg, rm if memory is None else None) if op == 0xAF and wide == whole else (LOST, reg)
        if 0x90 <= op <= 0x9F:
            return (LOST, rm) if memory is None else None
        if 0xC8 <= op <= 0xCF:
            return (LOST if wide < whole else SPOILED), op & 7 | (rex & 1) << 3, None
        if op in (0xA4, 0xA5, 0xAC, 0xAD, 0xB3, 0xBA, 0xBB, 0xAB):
            return (LOST if wide < whole else SPOILED, rm, None) if memory is None and (op != 0xBA or reg & 7 != 4) \
                else None
        if op in (0xC0, 0xC1):
            if memory is None:
                raise UnknownInstruction("%02X" % op)
            return SPOILED, reg, None
        if op in (0xB0, 0xB1):
            return SPOILED, RAX, reg
        if op in (0x05, 0x31, 0xA2):
            return LOST, RAX
        if op == 0x0B:
            return (END,)
        if op == 0x73 and memory is None:  # the other half of a register just read: it is not a value
            return LOST16, rm
        if op in (0x57, 0xEF) and reg == rm and memory is None:
            return LOST16, reg
        return None
    if table == 5 and op in (0x10, 0x11, 0x28, 0x29, 0x6E, 0x6F, 0x7E, 0x7F, 0xD6):  # (AVX: up to four halves)
        raise UnknownInstruction("%02X" % op)
    if table == 5 and op in (0x2C, 0x2D, 0x50, 0xD7):
        return LOST, reg
    return None
