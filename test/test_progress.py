"""The progress of a translation (patchsmith/progress.py): how much is done and how much time is left.

Usage: python -I test/test_progress.py <empty_temp_folder>
- with a simulated clock: a real pace (texts of every length, a model that takes time to load, a PC that slows down);
  the time said is close to the real one and does not jump;
- in Project: groups, lines of the local translator, a group skipped, translator blocked, "Stop", second attempts,
  the live translator;
- the command line's output stays the one of before.
"""
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import backend, interruption, progress, project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def simulate(seconds_of, count, group, startup=0.0, by_line=True, seed=1):
    """A translation of 'count' texts on a simulated clock: [(time, percentage, minutes said or None)], total time."""
    rnd, now = random.Random(seed), [0.0]
    texts = ["x" * rnd.choice([4, 8, 12, 20, 40, 90, 200]) for _ in range(count)]
    p, said = progress.Progress(texts, lambda: now[0]), []

    def pass_time(seconds):
        end = now[0] + seconds
        while now[0] < end:
            now[0] = min(end, now[0] + 0.25)
            said.append((now[0], p.percent(), p.minutes_left()))
    for start in range(0, count, group):
        part = texts[start:start + group]
        p.group(part)
        if not start:
            pass_time(startup)
        if by_line:
            p.lines(part)
            for t in part:
                pass_time(seconds_of(len(t), rnd, start / count))
                p.line(t)
        else:
            pass_time(sum(seconds_of(len(t), rnd, start / count) for t in part))
    return said, now[0]


def quality_model(length, rnd, _done):
    return (1.2 + 0.03 * length) * rnd.uniform(0.6, 1.6)


def test_times():
    cases = {"local, Quality": (quality_model, 600, 60, 40.0, True),
             "local, Fast": (lambda n, r, _d: (0.3 + 0.005 * n) * r.uniform(0.6, 1.6), 1700, 60, 25.0, True),
             "online, by groups": (lambda n, r, _d: 0.05 + 0.002 * n * r.uniform(0.5, 2), 1700, 60, 0.0, False)}
    for name, case in cases.items():
        errors, ups, changes = [], 0, 0
        for seed in range(1, 9):
            said, total = simulate(*case, seed=seed)
            last = None
            for now, _, minutes in said:
                if minutes is None:
                    continue
                if now > 0.15 * total:
                    errors.append(abs(minutes * 60 - (total - now)) / max(120.0, total - now))
                if last is not None and minutes != last:
                    changes += 1
                    ups += minutes > last
                last = minutes
        errors.sort()
        check("%s: the time said is close to the real one (typical error %d%%, worst %d%%) and goes up %d times in 8 "
              "translations (%d changes)" % (name, 100 * errors[len(errors) // 2], 100 * errors[-1], ups, changes),
              errors[len(errors) // 2] < 0.2 and errors[-1] < 0.6 and ups <= 4)
    said, total = simulate(lambda n, r, done: quality_model(n, r, 0) * (3 if done >= 0.5 else 1), 600, 60, 40.0, True)
    late = [abs(m * 60 - (total - t)) / (total - t) for t, _, m in said if 0.75 * total < t < 0.95 * total]
    check("a PC that becomes three times slower halfway: the time left adapts (error %d%%)" % (100 * max(late)),
          max(late) < 0.4)
    percents = [x[1] for x in said]
    check("the percentage never goes back and never says 100 before the end",
          percents == sorted(percents) and percents[-1] <= 99 and percents[0] == 0)
    check("at first only the percentage: no time before having seen the speed",
          all(m is None for t, _, m in said if t < 40 + progress.FIRST_SECONDS / 2))

    p = progress.Progress(["abc"])
    p.percent = lambda: 45
    texts = {}
    for seconds in (5, 59, 65, 100, 24.6 * 60, 56 * 60, 90 * 60, 170 * 60):
        p.minutes_left = lambda s=seconds: progress._minutes(s)
        texts[seconds] = p.text()
    p.minutes_left = lambda: None
    check("in words, singular and plural (%s)" % list(texts.values()), list(texts.values()) == [
        "45% translated, less than a minute left", "45% translated, less than a minute left",
        "45% translated, about one minute left", "45% translated, about 2 minutes left",
        "45% translated, about 25 minutes left", "45% translated, about an hour left",
        "45% translated, about an hour and a half left", "45% translated, about 3 hours left"]
        and p.text() == "45% translated")


class Watched(backend.Backend):
    """A translator that notes the progress it sees at each request."""
    name = "watched"
    max_texts = 10

    def __init__(self, do=None):
        self.seen, self.do = [], do

    def translate_lines(self, lines, origin, dest_lang):
        p = progress.current()
        self.seen.append(p.percent() if p else None)
        if self.do:
            result = self.do(len(self.seen), lines)
            if result is not None:
                return result
        return ["[it] " + r for r in lines]


def new_project(base, name, log=silent):
    path = os.path.join(base, "profiles", name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": name, "game_folder": base, "source_language": "en", "target_language": "it", "file": []}, f)
    return project.Project(path, log)


def word(n):
    """A different word for every number: texts that differ only by a number are asked once (see test_same_names)."""
    return "".join("bdfgklmnrs"[int(c)] + "a" for c in str(n))


def test_project(base):
    texts = ["Dragon sword, shield, armor, helmet %s" % word(i + 10) for i in range(40)]
    b, lines = Watched(), []
    p = new_project(base, "groups", lines.append)
    failed = p.translate_texts(texts, b, "en", "it")
    check("Project: a quarter more at each group of ten, then no count (%s)" % b.seen,
          not failed and b.seen == [0, 25, 50, 75] and progress.current() is None)
    b = Watched()
    p.translate_texts(texts + ["Another sentence 1", "Another sentence 2"], b, "en", "it")
    check("a later translation counts only what is missing", b.seen == [0])

    def broken(call, _lines):
        if call == 2:
            raise ValueError("unexpected answer")
    b = Watched(broken)
    failed = new_project(base, "skipped").translate_texts(texts, b, "en", "it")
    check("a group skipped because of an error: the count goes on (%s)" % b.seen,
          failed == 10 and b.seen[:4] == [0, 25, 50, 75] and progress.current() is None)

    def blocked(call, _lines):
        if call == 3:
            raise backend.Blocked("too many requests")
    b = Watched(blocked)
    p = new_project(base, "blocked")
    p.translate_texts(texts, b, "en", "it")
    check("translator blocked: no count left on screen", b.seen == [0, 25, 50] and progress.current() is None
          and p.translation_outcome == "TRANSLATOR_BLOCKED")

    def stop(call, _lines):
        if call == 2:
            interruption.request_stop()
            interruption.check()
    try:
        new_project(base, "stopped").translate_texts(texts, Watched(stop), "en", "it")
        stopped = False
    except interruption.Interrupted:
        stopped = True
    interruption.reset()
    check("'Stop': no count left on screen", stopped and progress.current() is None)

    b = Watched(lambda call, got: [""] * len(got) if call == 1 else None)
    failed = new_project(base, "again").translate_texts(texts[:10], b, "en", "it")
    check("second attempts of the rejected texts: a phase without a count (%s)" % b.seen,
          not failed and b.seen == [0, None])

    b, p = Watched(), new_project(base, "live")
    p.recovery = False  # as in the translator started by a game
    p.translate_texts(texts, b, "en", "it")
    check("the live translator does not count", b.seen == [None] * 4)

    # the local translator says each line: a group can last minutes
    class Server:
        def launch(self):
            pass

        def call(self, path, data=None, timeout=180):
            if path == "/api/chat":
                seen.append(progress.current().percent())
                text = data["messages"][0]["content"].split("\n\n\n", 1)[1]
                return {"message": {"content": "IT " + text}, "done_reason": "stop", "eval_count": 5,
                        "eval_duration": 10 ** 8}
            return {"models": []}
    seen = []
    local = backend.Local("4b", log=silent, server=Server())
    new_project(base, "local").translate_texts(texts[:20], local, "en", "it")
    check("local translator: line by line inside a group (%s)" % seen, seen == [5 * i for i in range(20)])
    check("no translation under way: a sentence on its own (the test of the translator) works the same",
          progress.current() is None and _alone(Server))

    # the lines of the command line (and of the log) are the ones of before: one every tenth
    said = [x.strip() for x in lines if re.match(r"\s*Translated \d+ of", x)]
    check("command line: the same lines, nothing about the time left (%s)" % said,
          said == ["Translated 10 of 40 (25%)...", "Translated 20 of 40 (50%)...", "Translated 30 of 40 (75%)..."]
          and not any("left" in x and "minute" in x for x in lines))


def _alone(server):
    calls = []
    real = progress.current
    progress.current = lambda: calls.append(1)
    try:
        class Quiet(server):
            def call(self, path, data=None, timeout=180):
                return {"message": {"content": "Inizia"}, "done_reason": "stop"} if path == "/api/chat" else {}
        return backend.Local("4b", log=silent, server=Quiet()).translate_lines(["Start"], "en", "it") == ["Inizia"]
    finally:
        progress.current = real


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(os.path.join(base, "profiles"))
    project.PROJECT_FOLDER = os.path.join(base, "patchsmith")
    project.DATA_ROOT = project.PROJECT_FOLDER  # the user's data here too
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))
    test_times()
    test_project(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
