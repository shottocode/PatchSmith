"""Test of PatchSmith's own reader of the data compressed with Oodle (oodle_reader.py) and of the work shared among the
processors (oodle.py). The compressed data in data/oodle is synthetic, made by the author of lztans
(https://github.com/patodois/lztans, MIT License: see LICENSE.txt there), and nothing in it comes from a game.

python -I test/test_oodle.py
"""
import concurrent.futures
import hashlib
import json
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from patchsmith import interruption, oodle, oodle_reader  # noqa: E402

DATA = os.path.join(HERE, "data", "oodle")
problems = []


def check(name, condition):
    print("  %s %s" % ("OK " if condition else "NO ", name))
    if not condition:
        problems.append(name)


def sample(name):
    with open(os.path.join(DATA, name), "rb") as f:
        return f.read()


def refused(data, size):
    try:
        oodle_reader.decompress(data, size)
    except oodle_reader.DamagedData:
        return True
    return False


def test_samples():
    with open(os.path.join(DATA, "synthetic.json"), encoding="utf-8") as f:
        listed = [x for x in json.load(f) if os.path.exists(os.path.join(DATA, x["file"]))]  # (two big ones left out)
    wrong, done = [], {"decode": 0, "reject": 0}
    for x in listed:
        data, size = sample(x["file"]), x["decompressed_size"]
        good = refused(data, size) if x["expect"] == "reject" else \
            hashlib.sha256(oodle_reader.decompress(data, size)).hexdigest() == x["sha256"]
        done[x["expect"]] += 1
        if not good:
            wrong.append(x["id"])
    check("Kraken, Mermaid, Selkie and Leviathan, every kind of array: %d samples read, %d invalid ones refused %s"
          % (done["decode"], done["reject"], wrong or ""), not wrong and done["decode"] > 80 and done["reject"] == 10)
    check("repetitions made of repetitions", oodle_reader.decompress(sample("syn-nested-rle-work-max.bin"), 127)
          == b"A" * 127 and refused(sample("syn-nested-rle-work-max.bin"), 126))


def test_blocks():
    text = os.urandom(300000)
    stored = b"\xcc\x06" + text[:1 << 18] + b"\x4c\x06" + text[1 << 18:]
    check("blocks that are not compressed, and one byte repeated", oodle_reader.decompress(stored, len(text)) == text
          and oodle_reader.decompress(b"\x8c\x06\x07\xff\xffz", 70000) == b"z" * 70000
          and oodle_reader.decompress(b"", 0) == b"")
    check("empty, cut or unknown data: refused", all(refused(d, 100) for d in (
        b"", b"\x8c", b"\x8c\x06", b"\x4c\x06abc", b"\x8c\x05" + bytes(200), b"plain text" * 20, b"\x8c\x86" + bytes(99))))


def test_damaged():
    """Damaged data ends in an error or in wrong bytes, in a short time: never in another kind of error."""
    chosen, start, tried = random.Random(80), time.monotonic(), 0
    names = [n for n in sorted(os.listdir(DATA)) if n.endswith(".bin") and os.path.getsize(os.path.join(DATA, n)) < 5000]
    others = []
    for name in names * 6:
        data = bytearray(sample(name))
        for _ in range(chosen.randint(1, 4)):
            data[chosen.randrange(2, len(data))] = chosen.randrange(256)
        if chosen.random() < 0.3:
            del data[chosen.randrange(2, len(data)):]
        tried += 1
        try:
            out = oodle_reader.decompress(data, 20000)
            if len(out) != 20000:
                others.append((name, len(out)))
        except oodle_reader.DamagedData:
            pass
        except Exception as e:
            others.append((name, repr(e)))
        if time.monotonic() - start > 40:
            break
    check("%d damaged samples: only the expected error %s" % (tried, others[:3] or ""), not others and tried > 100)


def test_together():
    with open(os.path.join(DATA, "synthetic.json"), encoding="utf-8") as f:
        size = next(x["decompressed_size"] for x in json.load(f) if x["file"] == "syn-kraken-m1-scale3.bin")
    data = sample("syn-kraken-m1-scale3.bin")
    right = oodle_reader.decompress(data, size)

    def one(i):
        if i == 5:
            raise KeyError(i)
        return oodle.decompress(data if i != 7 else data[:50], size)
    for workers in (1, 3):
        with oodle.together(workers) as run:
            shared = oodle._pool is not None
            result = list(run(one, range(40)))
        check("%s: in order, the errors are those of each file" % ("shared among 3 processors" if shared else "in turn"),
              [i for i, _ in result] == list(range(40)) and isinstance(result[5][1], KeyError)
              and isinstance(result[7][1], oodle.OodleError)
              and all(x == right for i, x in result if i not in (5, 7)) and oodle._pool is None)
    many = [(data, size)] * 100 + [(b"\xcc\x06end", 3)]  # a big file: its blocks are shared too
    with oodle.together(3) as run:
        inside = [x for _, x in run(lambda _: oodle.unpack(iter(many)), range(2))]
        wrong = next(run(lambda _: oodle.unpack(many + [(data[:50], size)]), [0]))[1]
    check("the blocks of one file: in order, and one that is damaged is enough to refuse it",
          inside == [[right] * 100 + [b"end"]] * 2 == [oodle.unpack(many)] * 2 and isinstance(wrong, oodle.OodleError))
    if hasattr(concurrent.futures, "InterpreterPoolExecutor"):
        check("with a recent Python the work is really shared", shared)
        with oodle.together(3) as run:  # whoever stops halfway (the Stop button) does not leave work behind
            next(run(one, range(100000)))
        check("stopped halfway: closed at once", oodle._pool is None)
        start = time.monotonic()
        threading.Timer(1, interruption.request_stop).start()
        try:
            with oodle.together(3) as run:  # in the middle of a file of gigabytes
                next(run(lambda _: oodle.unpack((data, size) for _ in range(10 ** 7)), [0]))
            stopped = False
        except interruption.Interrupted:
            stopped = True
        finally:
            interruption.reset()
        check("Stop in the middle of a big file: at once (%.1f s)" % (time.monotonic() - start),
              stopped and oodle._pool is None and time.monotonic() - start < 15)


def main():
    test_samples()
    test_blocks()
    test_damaged()
    test_together()
    print("\n%s" % ("ALL GOOD" if not problems else "PROBLEMS: %d\n  %s" % (len(problems), "\n  ".join(problems))))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
