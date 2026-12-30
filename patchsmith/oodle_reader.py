"""PatchSmith's own reader of the data compressed with Oodle (Kraken, Mermaid, Selkie and Leviathan), the formats of
Unreal 4.27+ and 5: no library of the game or of its owner is needed. Pure Python: about a second for 1 MB, enough for
the .locres files; it only reads, the files written by PatchSmith are not compressed.

It is a rewriting in Python of lztans (https://github.com/patodois/lztans), written by its author from a description
of the format and not from the code of Oodle, and used here under the MIT License:

Copyright (c) 2026 patodois

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The format: blocks of 256 KB, each made of parts of 128 KB. A part is a series of commands ("copy n literals, then n
bytes from this distance back"); literals, commands, distances and lengths are separate arrays of bytes, each packed
in its own way (Huffman, tANS, repetitions, or not at all).
"""

BLOCK, PART, PIECE = 1 << 18, 1 << 17, 1 << 16
_KRAKEN, _MERMAID, _LEVIATHAN = 0x06, 0x0A, 0x0C  # (Selkie is a Mermaid that uses fewer features)
_LONGEST = 11  # bits of a Huffman code
_CODES = 1 << _LONGEST
_DEPTH = 24  # arrays inside arrays
_WORK = 16 << 20  # bytes unpacked for a block at most: a damaged file cannot take minutes
_PAD = bytes(8)
_REVERSED = [int(format(i, "011b")[::-1], 2) for i in range(_CODES)]


class DamagedData(Exception):
    """The data is not valid, or uses a feature that no known game uses."""


def _check(right, what):
    if not right:
        raise DamagedData(what)


def decompress(data, size):
    """The 'size' bytes that were compressed into 'data'."""
    try:
        return _decompress(bytes(data), size)
    except (IndexError, ValueError, OverflowError) as e:  # a field that goes past the end of the data
        raise DamagedData("truncated-data") from e


def _decompress(data, size):
    out, pos, base = bytearray(), 0, 0
    while len(out) < size:
        left = min(size - len(out), BLOCK)
        first, codec = data[pos], data[pos + 1]
        pos += 2
        _check(first & 0x3F == 0x0C, "block-header")
        _check(codec in (_KRAKEN, _MERMAID, _LEVIATHAN), "unknown-codec")
        if first & 0x80:
            base = len(out)  # this block and the next ones do not look further back than here
        if first & 0x40:  # not compressed
            _check(pos + left <= len(data), "truncated-data")
            out += data[pos:pos + left]
            pos += left
            continue
        head = int.from_bytes(data[pos:pos + 3], "big")
        pos += 3
        packed = head & 0x3FFFF
        if packed == 0x3FFFF:  # the same byte all along
            _check(head >> 18 == 1, "block-size")
            out += data[pos:pos + 1] * left
            _check(pos < len(data), "truncated-data")
            pos += 1
            continue
        _check(pos + packed + 1 <= len(data), "truncated-data")
        _block(data[pos:pos + packed + 1], codec, out, left, base)
        pos += packed + 1
    return bytes(out)


def _block(data, codec, out, left, base):
    pos, work = 0, [0]
    while left:
        size = min(left, PART)
        _check(len(data) - pos >= 4, "truncated-part")
        head = int.from_bytes(data[pos:pos + 3], "big")
        if not head & 0x800000:  # only an array of bytes
            part, used = _array(data, pos, size, 0, work)
            _check(len(part) == size, "part-size")
            out += part
            pos += used
        else:
            mode, packed = head >> 19 & 0xF, head & 0x7FFFF
            pos += 3
            body = data[pos:pos + packed]
            _check(len(body) == packed, "truncated-part")
            if packed < size:
                end = len(out) + size
                _PARTS[codec](body, mode, out, base, end, work)
                _check(len(out) == end, "part-size")
            else:
                _check(packed == size and mode == 0, "part-header")
                out += body
            pos += packed
        left -= size
    _check(pos == len(data), "unused-data")


# ---------------------------------------------------------------- bits

class _Bits:
    """Bits read from the most significant one of the first byte. (Backward streams are read from the reversed data.)
    After the end there are zeros: whoever reads checks at the end how much was used."""

    def __init__(self, data):
        self.size, self.data, self.bit = len(data), data + _PAD, 0

    def peek(self, count):  # up to 32 bits
        at = self.bit >> 3
        window = self.data[at:at + 5]
        value = int.from_bytes(window, "big") << 8 * (5 - len(window))
        return value >> 40 - (self.bit & 7) - count & (1 << count) - 1

    def read(self, count):
        value = self.peek(count)
        self.bit += count
        return value

    def zeros(self):
        """How many zeros there are before the next 1 (not read)."""
        value = self.peek(32)
        _check(value, "too-many-zero-bits")
        return 32 - value.bit_length()

    def unary(self):
        total = 0
        while not self.peek(32):
            self.bit += 32
            total += 32
            _check(total < 4096 and self.bit <= 8 * self.size + 32, "unary-number")
        zeros = self.zeros()
        self.bit += zeros + 1
        return total + zeros

    def used(self):
        """Bytes read, the last one also in part."""
        return self.bit + 7 >> 3

    def beyond(self):
        return self.bit > 8 * self.size


def _signed(value):
    return value >> 1 ^ -(value & 1)


# ---------------------------------------------------------------- arrays

def _array(data, pos, limit, depth, work):
    """(bytes, how much of 'data' it takes) of the array at 'pos', of at most 'limit' bytes."""
    _check(depth <= _DEPTH, "too-many-nested-arrays")
    first = data[pos]
    kind = first >> 4 & 7
    if kind == 0:  # not packed
        if first >= 0x80:
            size, at = (first << 8 | data[pos + 1]) & 0xFFF, pos + 2
        else:
            size, at = first << 16 | data[pos + 1] << 8 | data[pos + 2], pos + 3
        _check(size <= limit and at + size <= len(data), "array-size")
        return data[at:at + size], at + size - pos
    _check(kind <= 5, "kind-of-array")
    if first >= 0x80:
        head, at = first << 16 | data[pos + 1] << 8 | data[pos + 2], pos + 3
        packed = head & 0x3FF
        size = packed + (head >> 10 & 0x3FF) + 1
    else:
        head, at = int.from_bytes(data[pos + 1:pos + 5], "big"), pos + 5
        packed, size = head & 0x3FFFF, ((first & 0xF) << 14 | head >> 18) + 1
        _check(packed < size, "array-size")
    _check(size <= limit and at + packed <= len(data), "array-size")
    work[0] += size
    _check(work[0] <= _WORK, "too-much-data-in-a-block")
    body = data[at:at + packed]
    if kind == 1:
        out = _tans(body, size)
    elif kind == 3:
        out = _repetitions(body, size, depth, work)
    elif kind == 5:
        out = _joined(body, size, depth, work)
    else:
        out = _huffman(body, size, kind == 4)
    return out, at + packed - pos


def _joined(body, size, depth, work):
    count = body[0]
    _check(count & 0x7F >= 2 and len(body) >= 6, "joined-arrays")
    if count & 0x80:
        (out,), used = _sliced(body, 0, 1, size, depth, work)
    else:
        out, used = bytearray(), 1
        for _ in range(count):
            part, n = _array(body, used, size - len(out), depth + 1, work)
            out += part
            used += n
    _check(len(out) == size and used == len(body), "joined-arrays")
    return bytes(out)


def _repetitions(body, size, depth, work):
    """Literals from the start, commands from the end."""
    _check(body, "empty-array")
    if len(body) == 1:
        return body * size
    if body[0]:  # the first part is an array in its turn
        start, used = _array(body, 0, BLOCK, depth + 1, work)
        data = start + body[used:]
    else:
        data = body[1:]
    out, at, end, fill = bytearray(), 0, len(data), b"\0"
    while at < end:
        end -= 1
        command = data[end]
        copy = run = 0
        if command == 0 or command > 0x2F:
            copy, run = ~command & 15, command >> 4
        elif command == 1:
            _check(at < end, "repetitions")
            fill = data[at:at + 1]
            at += 1
            continue
        else:
            _check(end > at, "repetitions")
            end -= 1
            value = command << 8 | data[end]
            if command >= 0x10:
                copy, run = value - 4096 & 63, value - 4096 >> 6
            elif command >= 9:
                run = (value - 0x8FF) * 128
            else:
                copy = (value - 511) * 64
        _check(copy <= end - at and copy + run <= size - len(out), "repetitions")
        out += data[at:at + copy]
        out += fill * run
        at += copy
    _check(len(out) == size, "repetitions")
    return bytes(out)


def _sliced(data, pos, count, limit, depth, work):
    """('count' arrays made of pieces of others, how much of 'data' they take)."""
    start, head = pos, data[pos]
    _check(head & 0x80, "sliced-arrays")
    pos += 1
    sources, total = [], 0
    for _ in range(head & 0x3F or count):
        part, used = _array(data, pos, limit - total, depth + 1, work)
        sources.append(part)
        total += len(part)
        pos += used
    if not head & 0x3F:
        return sources, pos - start
    flags = data[pos] | data[pos + 1] << 8
    pos += 2
    index, used = _array(data, pos, total, depth + 1, work)
    pos += used
    both = flags & 0x8000  # the source of a piece and the width of its length are in the same byte
    if both:
        widths, index = [x >> 4 for x in index], [x & 15 for x in index]
    else:
        _check(len(index) >= count, "sliced-arrays")
        widths, used = _array(data, pos, len(index) - count, depth + 1, work)
        pos += used
        _check(len(widths) == len(index) - count and max(widths, default=0) <= 16, "sliced-arrays")
    size = flags & 0x3FFF
    stream = data[pos:pos + size]
    _check(len(stream) == size and index and index[-1] == 0, "sliced-arrays")
    pos += size
    streams = _Bits(stream), _Bits(stream[::-1])
    lengths = [(1 << w) + streams[i & 1].read(w) for i, w in enumerate(widths)]
    _check(not streams[0].beyond() and not streams[1].beyond(), "sliced-arrays")
    cursors, out, at, taken = [0] * len(sources), [], 0, 0
    for _ in range(count):
        array = bytearray()
        while index[at]:
            source, length = index[at] - 1, lengths[taken]
            _check(cursors[source] + length <= len(sources[source]), "sliced-arrays")
            array += sources[source][cursors[source]:cursors[source] + length]
            cursors[source] += length
            at += 1
            taken += 1
        at += 1
        taken += 1 if both else 0  # (the end of an array has a length too)
        out.append(bytes(array))
    _check(at == len(index) and taken == len(lengths) and cursors == [len(x) for x in sources], "sliced-arrays")
    return out, pos - start


def _symbols(bits, count, extras):
    """The 'count' symbols that are used, in order: ranges of consecutive ones and the gaps between them."""
    symbols, symbol, extras = [], 0, list(extras)
    if len(extras) & 1:
        width = extras.pop(0)
        _check(width < 8, "symbols")
        symbol = bits.read(width + 1) + (1 << width + 1) - 1
    for a, b in zip(extras[::2], extras[1::2]):
        _check(a < 9 and b < 8, "symbols")
        length = bits.read(a) + (1 << a)
        gap = bits.read(b + 1) + (1 << b + 1) - 1
        _check(symbol + length <= 256, "symbols")
        symbols += range(symbol, symbol + length)
        symbol += length + gap
    left = count - len(symbols)
    _check(left > 0 and symbol + left <= 256, "symbols")
    return symbols + list(range(symbol, symbol + left))


def _extras(bits, count):
    """How many numbers describe the ranges of 'count' symbols."""
    if count == 256:
        return 0
    size = 2 * min(257 - count, count)
    width = (size - 1).bit_length()
    unused = (1 << width) - size
    value = bits.peek(width)
    if value >> 1 >= unused:
        bits.bit += width
        return value - unused
    bits.bit += width - 1
    return value >> 1


def _code_lengths(bits):
    """[(symbol, bits of its code)] of a Huffman array."""
    if bits.read(1):
        _check(not bits.read(1), "Huffman-codes")
        low = bits.read(2)
        count = bits.read(8) + 1
        numbers = [bits.unary() for _ in range(count + _extras(bits, count))]
        lengths, mean = [], 30
        for number in numbers[:count]:
            delta = _signed(number << low | bits.read(low))
            lengths.append(delta + (mean >> 2) + 1)
            mean += delta
        return list(zip(_symbols(bits, count, numbers[count:]), lengths))
    if not bits.read(1):
        count, width = bits.read(8), bits.read(3)
        _check(count >= 2 and width <= 4, "Huffman-codes")
        return [(bits.read(8), bits.read(width) + 1) for _ in range(count)]
    low, skip, symbol, mean, codes = bits.read(2), bits.read(1), 0, 32, []
    while symbol < 256:
        if not skip:
            symbol += _gamma(bits)
            if symbol >= 256:
                break
        skip = 0
        for _ in range(_gamma(bits)):
            zeros = bits.zeros()
            _check(zeros <= 20 >> low and symbol < 256, "Huffman-codes")
            bits.bit += zeros + 1
            length = _signed(zeros << low | bits.read(low)) + (mean + 2 >> 2)
            _check(0 < length <= _LONGEST, "Huffman-codes")
            mean = length + (3 * mean + 2 >> 2)
            codes.append((symbol, length))
            symbol += 1
    _check(symbol == 256 and len(codes) >= 2, "Huffman-codes")
    return codes


def _gamma(bits):
    zeros = bits.zeros()
    _check(zeros < 8, "Huffman-codes")
    bits.bit += zeros + 1
    return (1 << zeros + 1) + bits.read(zeros + 1) - 1


def _huffman(body, size, six):
    bits = _Bits(body)
    codes = _code_lengths(bits)
    _check(not bits.beyond() and all(0 < n <= _LONGEST for _, n in codes), "Huffman-codes")
    table, slot = [None] * _CODES, 0
    for symbol, length in sorted(codes, key=lambda x: x[1]):  # (the order of the symbols is kept)
        width = 1 << _LONGEST - length
        _check(slot + width <= _CODES, "Huffman-codes")
        entry = bytes((symbol,)), length
        for i in range(slot, slot + width):
            table[_REVERSED[i]] = entry
        slot += width
    _check(slot == _CODES, "Huffman-codes")
    more = _several(table) if size > 3000 else None
    rest = body[bits.used():]
    if not six:
        return _three(rest, size, table, more)
    split = 3 + int.from_bytes(rest[:3], "little")
    _check(split <= len(rest), "Huffman-streams")
    half = size + 1 >> 1
    return _three(rest[3:split], half, table, more) + _three(rest[split:], size - half, table, more)


def _several(table):
    """For each 11 bits, all the symbols that are complete in them: (symbols, their bits, how many)."""
    out = []
    for i, (symbols, used) in enumerate(table):
        while True:
            symbol, length = table[i >> used]
            if used + length > _LONGEST:
                break
            symbols += symbol
            used += length
        out.append((symbols, used, len(symbols)))
    return out


def _three(data, size, table, more):
    """Three streams of codes, one symbol each in turn: one from the start of the data, two that go towards each
    other in the rest."""
    split = 2 + (data[0] | data[1] << 8)
    _check(split <= len(data), "Huffman-streams")
    rest = data[split:]
    out = bytearray(size)
    out[::3], a = _codes(data[2:split], (size + 2) // 3, table, more)
    out[1::3], b = _codes(rest[::-1], (size + 1) // 3, table, more)
    out[2::3], c = _codes(rest, size // 3, table, more)
    _check(a == split - 2 and b + c == len(rest), "Huffman-streams")
    return bytes(out)


def _codes(data, count, table, more):
    """('count' symbols, bytes used) of a stream: bits from the least significant one of the first byte."""
    end, data, bit, parts, number = len(data), data + _PAD, 0, [], int.from_bytes
    add = parts.append
    if more:
        while count > 55:  # five times 11 bits at a time
            value = number(data[bit >> 3:(bit >> 3) + 8], "little") >> (bit & 7)
            _check(bit >> 3 <= end, "Huffman-streams")
            symbols, a, n = more[value & 2047]
            add(symbols)
            value >>= a
            symbols, b, m = more[value & 2047]
            add(symbols)
            value >>= b
            symbols, c, k = more[value & 2047]
            add(symbols)
            value >>= c
            symbols, d, j = more[value & 2047]
            add(symbols)
            symbols, e, i = more[value >> d & 2047]
            add(symbols)
            bit += a + b + c + d + e
            count -= n + m + k + j + i
    while count > 0:
        value = number(data[bit >> 3:(bit >> 3) + 8], "little") >> (bit & 7)
        for _ in range(min(count, 5)):
            symbol, length = table[value & 2047]
            add(symbol)
            value >>= length
            bit += length
        count -= 5
    return b"".join(parts), bit + 7 >> 3


def _tans(body, size):
    _check(size >= 5 and len(body) >= 8, "tANS-array")
    bits = _Bits(body)
    width, weights = _weights(bits)
    table = _states(width, weights)
    _check(bits.used() < len(body), "tANS-array")
    data = body[bits.used():]
    length, data, back = len(data), data + _PAD, data[::-1] + _PAD
    mask, number = (1 << width) - 1, int.from_bytes
    value, other = number(data[:8], "little"), number(back[:8], "little")
    a, b, c, d, e = value & mask, other & mask, value >> width & mask, other >> width & mask, value >> 2 * width & mask
    bit, bit_back = 3 * width, 2 * width
    out = bytearray()
    for _ in range((size - 5) // 5):  # five states take turns; each round reads from the other end of the data
        value = number(data[bit >> 3:(bit >> 3) + 8], "little") >> (bit & 7)
        symbol1, n, base, low = table[a]
        a = base + (value & low)
        value >>= n
        symbol2, m, base, low = table[b]
        b = base + (value & low)
        value >>= m
        symbol3, k, base, low = table[c]
        c = base + (value & low)
        value >>= k
        symbol4, j, base, low = table[d]
        d = base + (value & low)
        symbol5, i, base, low = table[e]
        e = base + (value >> j & low)
        out += bytes((symbol1, symbol2, symbol3, symbol4, symbol5))
        bit, bit_back = bit_back, bit + n + m + k + j + i
        data, back = back, data
    states = [a, b, c, d, e]
    value = number(data[bit >> 3:(bit >> 3) + 8], "little") >> (bit & 7)
    for i in range((size - 5) % 5):
        symbol, n, base, low = table[states[i]]
        out.append(symbol)
        states[i] = base + (value & low)
        value >>= n
        bit += n
    _check(max(states) < 256 and (bit + 7 >> 3) + (bit_back + 7 >> 3) == length, "tANS-streams")
    return bytes(out) + bytes(states)


def _weights(bits):
    """(bits of a state, [(symbol, how many states it has)])."""
    _check(not bits.read(1), "tANS-weights")
    width = bits.read(2) + 8
    size, out = 1 << width, []
    if bits.read(1):
        low = bits.read(3)
        count = bits.read(8) + 1
        _check(count >= 2, "tANS-weights")
        numbers = [bits.unary() for _ in range(count + _extras(bits, count))]
        mean = 6
        for symbol, number in zip(_symbols(bits, count, numbers[count:]), numbers):
            _check(number + low <= 15, "tANS-weights")
            value = bits.read(number + low) + (1 << number + low) - (1 << low)
            quarter = mean >> 2
            limit = 2 * quarter
            if value <= limit:
                value = quarter + _signed(value)
            mean += min(limit, value) - quarter
            out.append((symbol, value + 1))
    else:
        count = bits.read(3) + 1
        step = bits.read(width.bit_length())
        _check(1 <= step <= width, "tANS-weights")
        weight = 0
        for _ in range(count):
            symbol = bits.read(8)
            weight += bits.read(step)
            out.append((symbol, weight))
        last = size - sum(w for _, w in out)
        out.append((bits.read(8), last))
        _check(last >= weight and last > 1 and len({s for s, _ in out}) == len(out), "tANS-weights")
        out.sort()
    _check(not bits.beyond() and all(w > 0 for _, w in out) and sum(w for _, w in out) == size, "tANS-weights")
    return width, out


def _states(width, weights):
    """For each state: (symbol, bits to read, base of the next state, mask of those bits)."""
    size = 1 << width
    single = [s for s, w in weights if w == 1]
    count = size - len(single)
    regions, at = [], 0
    for i in range(4):
        regions.append([])
        at += count // 4 + (i < count % 4)
    turn = 0
    for symbol, weight in weights:
        if weight == 1:
            continue
        value = weight
        for i in range(4):
            offset = (i - turn) % 4
            for _ in range((weight - offset + 3) // 4 if weight > offset else 0):
                n = width + 1 - value.bit_length()
                regions[i].append((symbol, n, value << n & size - 1, (1 << n) - 1))
                value += 1
        turn += weight
    _check([len(x) for x in regions] == [count // 4 + (i < count % 4) for i in range(4)], "tANS-states")
    return sum(regions, []) + [(s, width, 0, size - 1) for s in single]


# ---------------------------------------------------------------- commands

def _start(body, out, base, end):
    """The first part of all begins with 8 bytes as they are: how many of 'body' they take."""
    if len(out) != base:
        return 0
    _check(end - base >= 8 and len(body) >= 8, "truncated-part")
    out += body[:8]
    return 8


def _distances(bits, codes, scale):
    """The distances of the codes, from one of the two streams."""
    data, bit, out, number = bits.data, bits.bit, [], int.from_bytes
    end = 8 * bits.size
    for code in codes:
        if scale:
            count = code >> 3
            base = (8 + (code & 7) << count) - 8
        elif code < 0xF0:
            count = (code >> 4) + 4
        else:
            count = code - 0xF0 + 16
        _check(count <= 31 and bit <= end, "distances")
        value = number(data[bit >> 3:(bit >> 3) + 5], "big") >> 40 - (bit & 7) - count & (1 << count) - 1
        bit += count
        if scale:
            out.append(base + value)
        elif code < 0xF0:
            out.append(((1 << count) + value << 4) + (code & 15) - 248)
        else:
            out.append(8322816 + (1 << count) + value)
    bits.bit = bit
    return out


def _sides(data, codes, extras, scale, lengths):
    """(distances, lengths): those of the two streams that go towards each other at the end of a part."""
    _check(data, "truncated-part")
    streams = _Bits(data), _Bits(data[::-1])
    zeros = streams[1].zeros()
    _check(zeros <= 10, "lengths")
    streams[1].bit += zeros
    count = streams[1].read(zeros + 1) - 1
    _check(count <= 512, "lengths")
    distances = [0] * len(codes)
    distances[::2] = _distances(streams[0], codes[::2], scale)
    distances[1::2] = _distances(streams[1], codes[1::2], scale)
    if scale > 1:
        distances = [d * scale + x for d, x in zip(distances, extras)]
    long = []
    for i in range(count):
        zeros = streams[i & 1].zeros()
        _check(zeros <= 12, "lengths")
        streams[i & 1].bit += zeros
        long.append(streams[i & 1].read(zeros + 7) - 64 + 255 + 3)
    _check(not streams[0].beyond() and not streams[1].beyond() and
           streams[0].used() + streams[1].used() == len(data) and lengths.count(255) == count, "distances")
    if not count:
        return distances, [x + 3 for x in lengths]
    long = iter(long)
    return distances, [next(long) if x == 255 else x + 3 for x in lengths]


def _add(out, literals, distance):
    """Literals that are the difference from the bytes 'distance' before."""
    at, count = len(out) - distance, len(literals)
    if count < 12:
        for x in literals:
            out.append(x + out[at] & 255)
            at += 1
        return
    for i in range(0, count, distance):  # (what is needed must be already written)
        part = literals[i:i + distance]
        n = len(part)
        a, b = int.from_bytes(part, "little"), int.from_bytes(out[at + i:at + i + n], "little")
        low = int.from_bytes(b"\x7f" * n, "little")
        out += ((a & low) + (b & low) ^ (a ^ b) & ~low & (1 << 8 * n) - 1).to_bytes(n, "little")


def _copy(out, distance, length):
    at = len(out) - distance
    if distance >= length:
        out += out[at:at + length]
    else:
        _check(distance >= 8, "distance-too-short")
        out += (out[at:] * (length // distance + 1))[:length]


def _kraken(body, mode, out, base, end, work):
    _check(mode <= 1, "mode")
    size = end - len(out)
    pos = _start(body, out, base, end)
    _check(not body[pos] & 0x80, "literals")
    literals, used = _array(body, pos, size, 0, work)
    pos += used
    commands, used = _array(body, pos, size, 0, work)
    pos += used
    scale = 0
    if body[pos] & 0x80:
        scale = body[pos] - 127
        pos += 1
    codes, used = _array(body, pos, len(commands), 0, work)
    pos += used
    extras = b""
    if scale > 1:
        extras, used = _array(body, pos, len(codes), 0, work)
        pos += used
        _check(len(extras) == len(codes), "distances")
    lengths, used = _array(body, pos, size >> 2, 0, work)
    distances, lengths = _sides(body[pos + used:], codes, extras, scale, lengths)
    distances, lengths, at = iter(distances), iter(lengths), 0
    first = second = third = distance = 8
    try:
        for command in commands:
            count = command & 3
            if count:
                if count == 3:
                    count = next(lengths)
                if mode:
                    out += literals[at:at + count]
                else:
                    _check(distance >= 8 or count <= distance, "distance-too-short")
                    _add(out, literals[at:at + count], distance)
                at += count
            which = command >> 6
            if which == 3:
                distance = next(distances)
                first, second, third = distance, first, second
            elif which == 0:
                distance = first
            elif which == 1:
                distance = second
                first, second = distance, first
            else:
                distance = third
                first, second, third = distance, first, second
            length = (command >> 2 & 15) + 2
            if length == 17:
                length = next(lengths) + 14
            start = len(out) - distance
            if start < base or distance < 1 or len(out) + length > end:
                raise DamagedData("distance-outside-the-data")
            if distance >= length:
                out += out[start:start + length]
            else:
                _copy(out, distance, length)
    except StopIteration:
        raise DamagedData("truncated-part") from None
    rest = literals[at:]
    _check(at <= len(literals) and len(out) + len(rest) == end and next(distances, None) is None and
           next(lengths, None) is None, "unused-data")
    if mode:
        out += rest
    else:
        _check(distance >= 8 or len(rest) <= distance, "distance-too-short")
        _add(out, rest, distance)


def _mermaid(body, mode, out, base, end, work):
    _check(mode <= 1, "mode")
    begin = len(out)
    size = end - begin
    pos = _start(body, out, base, end)
    literals, used = _array(body, pos, size, 0, work)
    pos += used
    commands, used = _array(body, pos, size, 0, work)
    pos += used
    split = len(commands)
    if size > PIECE:
        split = body[pos] | body[pos + 1] << 8
        _check(split <= len(commands), "commands")
        pos += 2
    count = body[pos] | body[pos + 1] << 8
    pos += 2
    if count == 0xFFFF:
        high, used = _array(body, pos, size >> 1, 0, work)
        pos += used
        low, used = _array(body, pos, size >> 1, 0, work)
        pos += used
        _check(len(high) == len(low), "distances")
        near = [a << 8 | b for a, b in zip(high, low)]
    else:
        _check(pos + 2 * count <= len(body), "truncated-part")
        near = [a | b << 8 for a, b in zip(body[pos:pos + 2 * count:2], body[pos + 1:pos + 2 * count:2])]
        pos += 2 * count
    counts = int.from_bytes(body[pos:pos + 3], "little")
    pos += 3
    counts = [counts >> 12, counts & 0xFFF]
    for i in range(2):
        if counts[i] == 4095:
            counts[i] = body[pos] | body[pos + 1] << 8
            pos += 2
    _check(size > PIECE or not counts[1], "distances")
    far = []
    for i in range(2):
        furthest, found = begin - base + i * PIECE, []
        for _ in range(counts[i]):
            value = body[pos] | body[pos + 1] << 8 | body[pos + 2] << 16
            pos += 3
            if furthest >= 0xC00000 - 1 and value >= 0xC00000:
                value += body[pos] << 22
                pos += 1
            _check(value <= furthest, "distance-outside-the-data")
            found.append(value)
        far.append(found)
    near, recent, at = iter(near), 8, 0
    try:
        for i in range(2 if size > PIECE else 1):
            piece, piece_end = begin + i * PIECE, end if i else min(end, begin + PIECE)
            distant = iter(far[i])
            for command in commands[split:] if i else commands[:split]:
                count, length, source = 0, 0, None
                if command >= 24:
                    count, length = command & 7, command >> 3 & 15
                    if command < 128:
                        source = near
                elif command >= 3:
                    length, source = command + 5, distant
                else:
                    value = body[pos]
                    pos += 1
                    if value > 251:
                        value += 4 * (body[pos] | body[pos + 1] << 8)
                        pos += 2
                    if command == 0:
                        count = value + 64
                    elif command == 1:
                        length, source = value + 91, near
                    else:
                        length, source = value + 29, distant
                if count:
                    if mode:
                        out += literals[at:at + count]
                    else:
                        _check(0 < recent <= len(out) - base and (recent >= 8 or count <= recent), "literals")
                        _add(out, literals[at:at + count], recent)
                    at += count
                if source is near:
                    recent = next(near)
                elif source is distant:
                    recent = len(out) - piece + next(distant)
                _check(0 < recent <= len(out) - base and len(out) + length <= piece_end, "distance-outside-the-data")
                _copy(out, recent, length)
            rest = piece_end - len(out)
            part = literals[at:at + rest]
            _check(len(part) == rest and next(distant, None) is None, "unused-data")
            if mode:
                out += part
            else:
                _check(0 < recent <= len(out) - base and (recent >= 8 or rest <= recent), "literals")
                _add(out, part, recent)
            at += rest
    except StopIteration:
        raise DamagedData("truncated-part") from None
    _check(at == len(literals) and next(near, None) is None and pos == len(body), "unused-data")


def _leviathan(body, mode, out, base, end, work):
    """Modes: 0 differences, 1 literals, 2 differences with the first of a run apart, 3 and 5 differences in 4 or 16
    arrays by position, 4 literals in 16 arrays by the byte before."""
    _check(mode <= 5, "mode")
    begin = len(out)
    size = end - begin
    pos = _start(body, out, base, end)
    scale = 0
    if body[pos] & 0x80:
        scale = body[pos] - 127
        pos += 1
    codes, used = _array(body, pos, size // 3, 0, work)
    pos += used
    extras = b""
    if scale > 1:
        extras, used = _array(body, pos, size // 3, 0, work)
        pos += used
        _check(len(extras) == len(codes), "distances")
    lengths, used = _array(body, pos, size // 5, 0, work)
    pos += used
    if mode < 2:
        literals, used = _array(body, pos, size, 0, work)
        arrays = [literals]
    else:
        arrays, used = _sliced(body, pos, {2: 2, 3: 4}.get(mode, 16), size, 0, work)
    pos += used
    if body[pos] & 0x80:
        _check(body[pos] == 0x83, "commands")
        lanes, used = _sliced(body, pos + 1, 8, size, 0, work)
        pos += 1
    else:
        lane, used = _array(body, pos, size, 0, work)
        lanes = [lane]
    distances, lengths = _sides(body[pos + used:], codes, extras, scale, lengths)
    cursors, distances = [0] * len(arrays), iter(distances)

    def run(count, distance):
        if mode == 1:
            at = cursors[0]
            out.extend(arrays[0][at:at + count])
            cursors[0] = at + count
            return
        if mode == 4:
            for _ in range(count):
                which = out[-1] >> 4
                out.append(arrays[which][cursors[which]])
                cursors[which] += 1
            return
        if not count:
            return
        _check(0 < distance <= len(out) - base and (distance >= 8 or count <= distance), "literals")
        if mode in (3, 5):
            for _ in range(count):
                which = (len(out) - begin) % len(arrays)
                out.append(arrays[which][cursors[which]] + out[-distance] & 255)
                cursors[which] += 1
            return
        if mode == 2:
            out.append(arrays[1][cursors[1]] + out[-distance] & 255)
            cursors[1] += 1
            count -= 1
        at = cursors[0]
        _add(out, arrays[0][at:at + count], distance)
        cursors[0] = at + count

    recent, distance, front, back = [8] * 7, 8, 0, len(lengths)
    places = [iter(x) for x in lanes]
    single = places[0] if len(places) == 1 else None
    try:
        for _ in range(sum(map(len, lanes))):
            command = next(single or places[len(out) - begin & 7])
            count = command >> 3 & 3
            if count == 3:
                _check(front < back, "lengths")
                count = lengths[front]
                front += 1
            if count:
                run(count, distance)
            which = command >> 5
            distance = next(distances) if which == 7 else recent.pop(which)
            recent.insert(0, distance)
            del recent[7:]
            length = (command & 7) + 2
            if length == 9:
                _check(front < back, "lengths")
                back -= 1
                length = lengths[back] + 6
            _check(0 < distance <= len(out) - base and len(out) + length <= end, "distance-outside-the-data")
            _copy(out, distance, length)
    except StopIteration:
        raise DamagedData("truncated-part") from None
    run(end - len(out), distance)
    _check(cursors == [len(x) for x in arrays] and front == back and next(distances, None) is None, "unused-data")


_PARTS = {_KRAKEN: _kraken, _MERMAID: _mermaid, _LEVIATHAN: _leviathan}
