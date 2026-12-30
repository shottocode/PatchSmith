"""Oodle decompression (RAD Game Tools, now Epic): Unreal 4.27+ and 5 compress many files of their paks with it, the
.locres files with the texts too. The data is read by PatchSmith itself (see oodle_reader): it neither needs nor uses
the libraries of Oodle, which are proprietary. Writing never needs Oodle: the paks written by PatchSmith are not
compressed.

Reading a whole game (see unreal_texts) means unpacking gigabytes: with 'together' the work is shared among the
processors, each one with an interpreter of its own (Python 3.14 or later, like the one in the releases; with an
older one it is done in turn, with the same result).
"""
import collections
import concurrent.futures
import contextlib
import os

from . import interruption, oodle_reader

MAX_WORKERS = 8
AHEAD = 4  # files being read for each worker
_pool = None


class OodleError(Exception):
    pass


def decompress(data, size):
    """The 'size' bytes decompressed from 'data'. Damaged data is refused."""
    return unpack([(data, size)])[0]


def unpack(blocks):
    """The data of each (compressed data, size) of 'blocks', in order. Damaged data is refused."""
    pool, waiting, parts = _pool, collections.deque(), []
    try:
        if pool is None:
            return [oodle_reader.decompress(data, size) for data, size in blocks]
        for data, size in blocks:  # (a file can have thousands: a few at a time)
            waiting.append(pool.submit(oodle_reader.decompress, data, size))
            if len(waiting) >= MAX_WORKERS * AHEAD:
                parts.append(waiting.popleft().result())
            if _pool is not pool:
                raise OodleError("stopped")
        return parts + [x.result() for x in waiting]
    except oodle_reader.DamagedData as e:
        raise OodleError("damaged Oodle data (%s)" % e) from e


def _workers(wanted=None):
    """How many processors to use: not all, the computer must stay usable."""
    if not hasattr(concurrent.futures, "InterpreterPoolExecutor"):
        return 1
    return wanted or max(1, min(MAX_WORKERS, (os.cpu_count() or 1) - 2))


@contextlib.contextmanager
def together(workers=None):
    """Inside this, run(function, items) gives (item, function(item)...) in order, and what they decompress is shared
    among the processors. An exception of the function is given as the result."""
    global _pool
    workers = _workers(workers)
    if workers < 2 or _pool is not None:
        yield lambda function, items: ((x, _result(function, x)) for x in items)
        return
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pool = concurrent.futures.InterpreterPoolExecutor(
        workers, initializer=exec, initargs=("__import__('sys').path.insert(0,%r)" % root, {}))
    threads = concurrent.futures.ThreadPoolExecutor(workers + 2)
    _pool = pool

    def run(function, items):
        waiting, items = collections.deque(), iter(items)
        while True:
            while len(waiting) < workers * AHEAD:
                item = next(items, waiting)
                if item is waiting:
                    break
                waiting.append((item, threads.submit(_result, function, item)))
            if not waiting:
                return
            item, future = waiting.popleft()
            while not concurrent.futures.wait([future], 0.5).done:  # (some files take many seconds)
                interruption.check()
            yield item, future.result()

    try:
        yield run
    finally:
        _pool = None  # (whoever is reading a big file stops: see unpack)
        threads.shutdown(cancel_futures=True)
        pool.shutdown(cancel_futures=True)


def _result(function, item):
    try:
        return function(item)
    except Exception as e:  # whoever asked decides what to do with it
        return e
