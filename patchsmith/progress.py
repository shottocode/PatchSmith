"""How far the translation (or the download of the local translator) is, for the window's bar: how much is done and
how much time is left.

Project says which texts it translates (start), when it moves on to a group (group) and when it has finished (finish);
the local translator, which can take minutes for a group, also says each line (lines, line). The window asks for
current() ten times a second: None in the phases without a count (engine detection, second attempts, writing into the
game). Nothing here can stop a translation, and the command line does not use it.

The time left comes from the speed seen on this PC, over the last minutes: the wait for the first text (the local
translator loads its model) does not count. What is shown goes down with the clock and moves towards a new estimate a
little at a time, and it goes up only when it was clearly too low: it does not jump at every group of texts.
"""
import time

EXTRA = 25  # a text costs its characters plus the time for the request: a word is not 50 times faster than a sentence
FIRST_SECONDS = 20.0  # of translation, before saying how much time is left (less, if a tenth is already done)
WINDOW = (120.0, 300.0)  # seconds: the speed is the one of the last half of the work, from two to five minutes
SMOOTHING = 45.0  # seconds: how slowly the time shown moves towards a new estimate
DOWNLOAD_WINDOW = 60.0  # seconds: the speed of a download is the one of the last minute
GOES_UP = 1.25  # the time shown goes up only if it is this many times longer than the one on screen

_current = None


def weight(text):
    return len(text) + EXTRA


class _TimeLeft:
    """The time left as it is said on screen, from the estimate (seconds, or None) of who inherits from it."""

    def __init__(self, clock):
        self.clock = clock
        self._left = None  # (seconds left, when it was calculated)
        self._said = None  # the minutes on screen (see _minutes)

    def _estimate(self):
        raise NotImplementedError

    def minutes_left(self):
        """The minutes left, as said on screen (see _minutes), or None if it is too early to say."""
        estimate, now = self._estimate(), self.clock()
        if estimate is None:
            return None
        if self._left is not None:
            passed = now - self._left[1]
            left = max(0.0, self._left[0] - passed)
            estimate = left + (estimate - left) * min(1.0, passed / SMOOTHING)
        self._left = (estimate, now)
        minutes = _minutes(estimate)
        if self._said is None or minutes < self._said or estimate > 60 * GOES_UP * self._said:
            self._said = minutes
        return self._said


class Progress(_TimeLeft):
    """The progress of the translation of 'texts'. The times are those of 'clock' (seconds)."""

    def __init__(self, texts, clock=time.monotonic):
        super().__init__(clock)
        self.total = max(1, sum(weight(t) for t in texts))
        self._done = 0  # weight of the groups already finished
        self._group = 0  # weight of the group being translated...
        self._lines = self._lines_done = 0  # ...and of its lines, for who says them
        self._events = []  # [(time, work done)]: the first is the start

    # --- said by the translation ------------------------------------------------------------------------

    def group(self, texts):
        """A group of texts starts: the one before is finished (translated, or skipped because of an error)."""
        self._done += self._group
        self._group = sum(weight(t) for t in texts)
        self._lines = self._lines_done = 0
        self._note()

    def lines(self, lines):
        """The translator is ready and starts these lines of the group. Only the first time in a group: the others are
        the second attempts of some of the same lines."""
        if len(self._events) == 1:
            self._events = [(self.clock(), self._events[0][1])]  # the wait for the translator does not count
        if not self._lines:
            self._lines = sum(weight(n) for n in lines)

    def line(self, text):
        self._lines_done = min(self._lines, self._lines_done + weight(text))
        self._note()

    def _work(self):
        inside = self._group * self._lines_done / self._lines if self._lines else 0
        return min(self.total, self._done + inside)

    def _note(self):
        now, work = self.clock(), self._work()
        if self._events and work <= self._events[-1][1]:
            return
        # only the events of the window are needed, and the one before them
        while len(self._events) > 2 and self._events[2][0] <= self._window_start(now):
            del self._events[1]
        self._events.append((now, work))

    def _window_start(self, now):
        return now - min(WINDOW[1], max(WINDOW[0], (now - self._events[0][0]) / 2))

    # --- read by the window ------------------------------------------------------------------------------

    def percent(self):
        """From 0 to 99: at 100 there is something else to do (second attempts, writing into the game)."""
        return min(99, int(100 * self._work() / self.total))

    def _estimate(self):
        """Seconds left at the speed seen until now, None if it is too early to say."""
        events, now = list(self._events), self.clock()
        if len(events) < 2:
            return None
        last, work = events[-1]
        if last - events[0][0] < FIRST_SECONDS and work - events[0][1] < 0.1 * self.total:
            return None
        first = next((e for e in events[:-1] if e[0] >= self._window_start(last)), events[-2])
        if last <= first[0]:
            return None
        speed = (work - first[1]) / (last - first[0])
        # since the last text some time has passed: at most as much as the rest of this group
        pending = max(0, self._done + self._group - work)
        return max(self.total - work - pending, self.total - work - speed * (now - last)) / speed

    def text(self):
        """'45% translated, about 25 minutes left' (whole sentences: the window translates them)."""
        percent, minutes = self.percent(), self.minutes_left()
        if minutes is None:
            return "%d%% translated" % percent
        if minutes < 1:
            return "%d%% translated, less than a minute left" % percent
        if minutes == 1:
            return "%d%% translated, about one minute left" % percent
        if minutes < 60:
            return "%d%% translated, about %d minutes left" % (percent, minutes)
        if minutes == 60:
            return "%d%% translated, about an hour left" % percent
        if minutes == 90:
            return "%d%% translated, about an hour and a half left" % percent
        return "%d%% translated, about %d hours left" % (percent, minutes // 60)


class Download(_TimeLeft):
    """The progress of a download of 'total' bytes, in several parts (Ollama, the pieces of a model)."""

    def __init__(self, total, clock=time.monotonic):
        super().__init__(clock)
        self.total = max(1, total)
        self._parts = {}  # {part: bytes arrived}
        self._events = []  # [(time, bytes arrived since the start)], the last DOWNLOAD_WINDOW seconds
        self._resumed = 0  # bytes that were already here

    def arrived(self, part, count):
        """How much of the part is here now. The first number of a part is what an earlier download left."""
        if part not in self._parts:
            self._resumed += count
        self._parts[part] = count
        now, done = self.clock(), sum(self._parts.values()) - self._resumed
        if self._events and now - self._events[-1][0] < 1:
            return
        while len(self._events) > 2 and self._events[1][0] <= now - DOWNLOAD_WINDOW:
            del self._events[0]
        self._events.append((now, done))

    def _done(self):
        return min(self.total, sum(list(self._parts.values())))

    def percent(self):
        return min(99, int(100 * self._done() / self.total))

    def _estimate(self):
        events, now = list(self._events), self.clock()
        if len(events) < 2 or now - events[0][0] < 5 or events[-1][1] <= events[0][1]:
            return None
        return (self.total - self._done()) * (now - events[0][0]) / (events[-1][1] - events[0][1])

    def text(self):
        """'1.2 of 9.6 GB downloaded, about 12 minutes left' (whole sentences: the window translates them)."""
        done, minutes = (self._done() / 1e9, self.total / 1e9), self.minutes_left()
        if minutes is None:
            return "%.1f of %.1f GB downloaded" % done
        if minutes < 1:
            return "%.1f of %.1f GB downloaded, less than a minute left" % done
        if minutes == 1:
            return "%.1f of %.1f GB downloaded, about one minute left" % done
        if minutes < 60:
            return "%.1f of %.1f GB downloaded, about %d minutes left" % (done + (minutes,))
        if minutes == 60:
            return "%.1f of %.1f GB downloaded, about an hour left" % done
        if minutes == 90:
            return "%.1f of %.1f GB downloaded, about an hour and a half left" % done
        return "%.1f of %.1f GB downloaded, about %d hours left" % (done + (minutes // 60,))


def duration(seconds):
    """'about 25 minutes', to say how long a work takes before it starts."""
    minutes = _minutes(seconds)
    if minutes < 1:
        return "less than a minute"
    if minutes == 1:
        return "about one minute"
    if minutes < 60:
        return "about %d minutes" % minutes
    if minutes == 60:
        return "about an hour"
    if minutes == 90:
        return "about an hour and a half"
    return "about %d hours" % (minutes // 60)


def _minutes(seconds):
    """The minutes to say: 0.5 (less than one), 1 to 10 one by one, then every 5, 60, 90, then whole hours."""
    minutes = seconds / 60
    if minutes < 1:
        return 0.5
    if minutes < 9.5:
        return int(minutes + 0.5)
    if minutes < 55:
        return max(10, 5 * int(minutes / 5 + 0.5))
    return 60 if minutes < 75 else 90 if minutes < 105 else 60 * int(minutes / 60 + 0.5)


# --- the translation or download under way (one at a time: the window starts one work at a time) -------------

def start(texts):
    global _current
    _current = Progress(texts)
    return _current


def start_download(total):
    global _current
    _current = Download(total)
    return _current


def finish():
    global _current
    _current = None


def current():
    return _current
