#!/usr/bin/env python3
"""Find out by experiment why a test fails only sometimes.

  python3 why_flaky.py -- pytest tests                       # all flaky tests of this command
  python3 why_flaky.py --test 'tests/test_a.py::test_x' -- pytest tests
  python3 why_flaky.py --only order,tz -- npx vitest run
  python3 why_flaky.py --json -- go test ./...

It pins everything that can make a test flaky (order, random seed, hash seed,
time zone, network, CPU, a second copy) and then lets go of one thing at a
time. The thing that changes the result is the cause. For order problems it
also finds the test that causes the trouble and confirms it with a run of just
the two tests.

Exit code: 0 no flaky test seen, 1 at least one flaky test, 2 wrong usage.
Python 3.9+, standard library only.
"""
import argparse
import copy
import json
import os
import re
import sys
import time

import flakylib as lib

SURE = 0.01                           # p value below which a difference is worth a second look
CERTAIN = 1e-6                        # p value at which the second look can stop
ENOUGH = 1e-4                         # p value that is accepted after all rounds of the second look
EXPERIMENTS = ("order", "random", "hash", "tz", "clock", "offline", "stress", "copies", "serial")
REPEATABLE = frozenset({"order", "random", "hash", "tz", "clock", "offline"})   # same value, same result
CAUSES = {
    "order": ("order", "test order: another test changes something that this test uses"),
    "random": ("random", "random data: some random values break the test"),
    "hash": ("unordered", "order of a set or map: the test expects one fixed order"),
    "tz": ("timezone", "time zone: the result depends on the local time zone"),
    "clock": ("date", "calendar date: the test fails on some days"),
    "offline": ("network", "network: the test talks to another machine"),
    "stress": ("timing", "timing: the test does not really wait for something that is still running"),
    "copies": ("shared", "shared resource: a fixed port, file or database that two runs use at once"),
    "serial": ("parallel", "tests that run at the same time share something"),
    "leftover": ("leftover", "leftovers: the first run leaves something behind that breaks the next runs"),
    "inside": ("inside", "random inside the process: nothing that can be pinned from outside changes it"),
}
LABELS = {"order": "order shuffled", "random": "random seed changed", "hash": "hash seed changed",
          "tz": "time zone changed", "clock": "date changed", "offline": "network cut", "stress": "slow machine",
          "copies": "two copies at once", "serial": "one test at a time", "base": "everything pinned"}
NEXT = {
    "order": "Reset the shared state after each test, or give every test its own copy.",
    "random": "Fix the value that breaks (it may be a real bug), then test it with fixed input or a printed seed.",
    "unordered": "Sort before comparing, or compare as a set. Do not pin the hash seed in CI.",
    "timezone": "Use UTC in the code, or set the zone in the test on purpose and cover more than one.",
    "date": "Pass the date in, and test the special days as normal cases.",
    "network": "Replace the remote service with a local fake, keep one separate check for the real one.",
    "timing": "Wait for the event itself (join, await, poll with a deadline), never for a fixed time.",
    "shared": "Use port 0, a temporary folder or a database name per test.",
    "parallel": "Give each test its own data. A lock or a serial mark only hides shared state.",
    "leftover": "Clean up in a teardown that also runs after a failure, or use a temporary folder.",
    "inside": "Look at the lines below. If it is unseeded random data or map order, fix that. Otherwise it is a race.",
}
# Words in the test source that fit a cause. They only point at lines, they never decide,
# except to tell two things apart that no experiment can separate from outside.
CLUES = {
    "unordered": r"for .*:?= range |\bmap\[|HashMap|HashSet|Set\.of|Map\.of|\bset\(|\{[^:{}]*,[^:{}]*\}"
                 r"|(\.|_)(keys|values)\(|join\(",
    "random": r"\brand(om|\.|int|Int|N\()|Math\.random|new Random|ThreadLocalRandom|fastrand|uuid|faker|nanoid|choice\(",
    "timing": r"sleep|setTimeout|time\.After|waitForTimeout|Thread|\bgo func|spawn|async|await|Executor|timeout",
    "wait": r"\bsleep\(|waitForTimeout|setTimeout",
    "timezone": r"now\(|today|fromtimestamp|strftime|new Date|getHours|getDate|toLocale|time\.Local|\.Local\(|LocalDate"
                r"|systemDefault|localtime|\.Format\(|format\(",
    "date": r"now\(|today|Date\(|time\.Now|LocalDate|replace\(year|AddDate|plusYears",
    "network": r"https?://|urlopen|requests\.|fetch\(|http\.Get|HttpClient|TcpStream|create_connection|Dial",
    "shared": r"\b(port|PORT)\b|listen|bind|Listen|ServerSocket|/tmp/|gettempdir|tmpdir\(|TempDir|temp_dir|java\.io\.tmpdir"
              r"|open\(|writeFile|WriteFile|\.db\b|sqlite",
    "parallel": r"static|global|env::set_var|Setenv|t\.Parallel|AtomicU|concurrent|/tmp/|temp_dir|\bPORT\b",
    "order": r"global |static |environ|setenv|Setenv|process\.env|setProperty|mock|\bcache|\[[\"']\w+[\"']\] *=|= *\w+",
    "leftover": r"mkdir|open\(|write|insert|INSERT|create|gettempdir|tmpdir",
}


class Lab:
    """Runs the experiments and remembers every outcome."""

    def __init__(self, runner, args):
        self.runner, self.timeout, self.runs, self.checks = runner, args.timeout, [], 0
        self.pinned = {"tz": "UTC"}
        for name, value in (("random", 1), ("hash", 0)):
            if name in runner.can:
                self.pinned[name] = value

    def go(self, factor, level, keep=None, times=1, extra=None):
        cond = dict(self.pinned)
        cond.update(extra or {})
        if factor != "base":
            cond[factor] = level
        got = []
        for _ in range(times):
            got += lib.execute(self.runner, cond, keep=keep, timeout=self.timeout, same_seed=True)
        for run in got:
            run.factor, run.level, run.keep = factor, level, keep
        self.runs += got
        lib.progress(".")
        return got

    def really_shared(self, test_id, keep, pairs=6):
        """Two copies with the same seed also choose the same "random" port or file name.
        Try copies with their own random numbers, as in real life."""
        if "random" not in self.pinned:
            return True
        cond = {k: v for k, v in self.pinned.items() if k != "random"}
        for _ in range(pairs):
            got = lib.execute(self.runner, dict(cond, copies=2), keep=keep, timeout=self.timeout)
            self.checks += len(got)
            lib.progress(".")
            if any(r.tests[test_id].status == "fail" for r in got if test_id in r.tests):
                return True
        return False


def outcomes(runs, test_id):
    """[(level, failed)] for the runs in which the test ran."""
    out = []
    for r in runs:
        t = r.tests.get(test_id)
        if t is not None and t.status != "skip":
            out.append((r.level, t.status == "fail"))
        elif test_id == lib.WHOLE:
            out.append((r.level, False))
    return out


def count(rows):
    return sum(f for _, f in rows), len(rows)


def suspects_of(order_runs, victim):
    """Learn from shuffled runs which test disturbs `victim`.

    Returns (kind, tests): kind is 'polluter' if the victim fails exactly when
    one of the tests ran before it, 'helper' if it fails exactly when none of
    them did, or None if the order does not explain the result.
    """
    seen = [(set(r.before(victim)), r.tests[victim].status == "fail") for r in order_runs
            if victim in r.tests and r.tests[victim].status != "skip"]
    if not seen:
        return None, []
    everyone = set().union(*(b for b, _ in seen))
    for kind, bad in (("polluter", True), ("helper", False)):
        # A real polluter never ran before a passing victim.
        able = {t for t in everyone if all(f == bad for b, f in seen if t in b)}
        open_cases = [b & able for b, f in seen if f == bad]
        if not open_cases or any(not b for b in open_cases):
            continue
        chosen = []
        while open_cases:             # smallest group that explains every case
            best = max(sorted(able), key=lambda t: sum(t in b for b in open_cases))
            chosen.append(best)
            open_cases = [b for b in open_cases if best not in b]
        return kind, chosen
    return None, []


def rivals_of(order_runs, victim, kind):
    """All single tests that explain every shuffled run, best guess first.

    Usually there is one. Vitest shuffles every group of a file with the same
    seed, so an innocent pair can always change places together with the guilty
    one, and only a run of the two tests alone can tell them apart.
    """
    seen = [(set(r.before(victim)), (r.tests[victim].status == "fail") == (kind == "polluter")) for r in order_runs
            if victim in r.tests and r.tests[victim].status != "skip"]
    home = victim.rsplit(" > ", 1)[0].rsplit("::", 1)[0].rsplit("#", 1)[0]
    fits = [t for t in set().union(*(b for b, _ in seen)) if all((t in b) == bad for b, bad in seen)]
    return sorted(fits, key=lambda t: (not t.startswith(home), t))


def confirmed(kind, pair):
    """The run of only these tests shows what the shuffled runs promised."""
    bad, good = (pair["first"], pair["after"]) if kind == "polluter" else (pair["after"], pair["first"])
    return bad[1] > 0 and good[1] > 0 and bad[0] == bad[1] and not good[0]


def shrink(candidates, still_fails, limit=40):
    """Delta debugging: smallest part of `candidates` for which still_fails(part) is true."""
    parts, tries = 2, 0
    while len(candidates) > 1 and tries < limit:
        size = max(1, len(candidates) // parts)
        chunks = [candidates[i:i + size] for i in range(0, len(candidates), size)]
        for i, chunk in enumerate(chunks):
            rest = [c for k, other in enumerate(chunks) if k != i for c in other]
            tries += 1
            if still_fails(chunk):
                candidates, parts = chunk, 2
                break
            if len(chunks) > 2 and still_fails(rest):
                candidates, parts = rest, max(2, parts - 1)
                break
        else:
            if size == 1:
                break
            parts = min(len(candidates), parts * 2)
    return candidates


def pair_check(lab, victim, others, order_runs, wanted=3):
    """Run only `others` and the victim, others first and then victim first.

    Returns {'first': (fails, runs), 'after': (fails, runs)}."""
    keep, result = others + [victim], {"first": [0, 0], "after": [0, 0]}

    def note(runs):
        for r in runs:
            if victim not in r.tests or r.tests[victim].status == "skip":
                continue
            before = set(r.before(victim))
            side = "first" if set(others) <= before else "after" if not before & set(others) else None
            if side:
                result[side][0] += r.tests[victim].status == "fail"
                result[side][1] += 1

    if "exact" in lab.runner.can:
        note(lab.go("order", None, keep, wanted))
        note(lab.go("order", None, [victim] + others, wanted))
        return result
    # Other runners cannot take a list, but the same seed keeps the same
    # relative order for a part of the tests. Start with seeds that are known.
    seeds = [r.level for r in order_runs if victim in r.tests and set(others) <= set(r.before(victim))][:wanted]
    seeds += [r.level for r in order_runs if victim in r.tests and not set(others) & set(r.before(victim))][:wanted]
    for seed in seeds + list(range(101, 121)):
        if min(result["first"][1], result["after"][1]) >= wanted:
            break
        note(lab.go("order", seed, keep))
    return result


def decide(test_id, by_factor, order_runs=(), repeatable=REPEATABLE, reseeds=True):
    """Name the cause from the outcomes. Pure function, no runs.

    by_factor: {factor: [(level, failed), ...]}, 'base' holds the fully pinned runs.
    repeatable: factors for which the same value must give the same result.
    reseeds: the random seed is set again before every test (pytest only).
    Returns a dict with cause, factor, p value, kind and tests for order problems.
    """
    fails, total = count([o for rows in by_factor.values() for o in rows])
    if not total or not fails:
        return {"cause": "healthy"}
    if fails == total:
        return {"cause": "broken"}

    def chance(factor, ignore):
        """p value for: this factor changes the failure rate."""
        rows = by_factor[factor]
        rest = [o for f, other in by_factor.items() if f not in (factor, "serial") and f not in ignore for o in other]
        kf, nf = count(rows)
        kr, nr = count(rest)
        up, down = lib.fisher(kf, nf, kr, nr), lib.fisher(kr, nr, kf, nf)
        if factor in ("offline", "stress", "copies"):
            return up
        return down if factor == "serial" else min(up, down)

    found = {}
    for _ in range(2):                # second round: a factor that matters is no fair comparison for the others
        for factor, rows in by_factor.items():
            if factor == "base" or not rows or factor in found:
                continue
            p = chance(factor, set(found))
            if p > SURE:
                continue
            levels = {}
            for level, failed in rows:
                levels.setdefault(level, set()).add(failed)
            if factor in repeatable and any(len(v) > 1 for v in levels.values()):
                continue              # the same value gave two results, so it is not the cause
            found[factor] = p
    if "random" in found and not reseeds:
        # With one stream of random numbers for all tests, another order means other numbers.
        found.pop("order", None)
    if not found:
        return {"cause": "inside", "factor": "inside", "p": None, "also": []}
    factor = min(found, key=found.get)
    out = {"cause": CAUSES[factor][0], "factor": factor, "p": found[factor],
           "also": [CAUSES[f][0] for f in found if f != factor and f in REPEATABLE and found[f] <= SURE / 10]}
    if factor == "order":
        out["kind"], out["tests"] = suspects_of(order_runs, test_id)
    return out


def settle(decide_now, repeat, rounds=4):
    """Take a second look before a cause is named.

    Eight experiments with a limit of 1% each would blame an innocent condition
    for about one in eighty tests that fail like a coin. So a suspicious
    condition is repeated until the difference is certain or falls apart.
    """
    verdict = decide_now()
    for _ in range(rounds):
        if verdict.get("p") is None or verdict["p"] <= CERTAIN:
            return verdict
        repeat(verdict["factor"])
        verdict = decide_now()
    if verdict.get("p") is not None and verdict["p"] > ENOUGH:
        return {"cause": "inside", "factor": "inside", "p": None, "also": []}
    return verdict


def leftover(rows):
    """True for a test that passed first and then failed in every later run."""
    failed = [f for _, f in rows]
    return len(failed) >= 10 and not failed[0] and True in failed and all(failed[failed.index(True):]) \
        and failed.index(True) <= 2


def find_source(cwd, test):
    """(path, first line, lines) of the test function, or None."""
    names = [re.split(r"[\[({]", test.name)[0].split("/")[0].split("::")[-1]]
    paths = [os.path.join(cwd, test.file)] if test.file else []
    if not paths:
        cls = test.id.split("#")[0].split(".")[-1] if "#" in test.id else ""
        for base, dirs, files in os.walk(cwd):
            dirs[:] = [d for d in dirs if d not in ("node_modules", "target", "build", ".git", "vendor", ".venv")]
            for f in files:
                if f.endswith((".go", ".rs", ".java", ".kt", ".py")) and (not cls or f.split(".")[0] == cls):
                    paths.append(os.path.join(base, f))
    for path in paths:
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(lines):
            if names[0] and re.search(r"(def|func|fn|void|fun|test|it)\b.*(?<!\w)" + re.escape(names[0]) + r"(?!\w)", line):
                indent = len(line) - len(line.lstrip())
                end = i + 1
                while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
                    end += 1
                return path, i, lines[i:end + 1]
    return None


def clues(cwd, test, cause):
    """Lines of the test that fit the cause, as 'file:line  text'."""
    found = find_source(cwd, test)
    if not found or cause not in CLUES:
        return []
    path, start, lines = found
    rel = os.path.relpath(path, cwd)
    return ["%s:%d  %s" % (rel, start + i + 1, line.strip()) for i, line in enumerate(lines)
            if i and re.search(CLUES[cause], line)][:4]


def same_items(message):
    """True if the message shows the same words twice, only in another order."""
    quoted = r"\[([^\[\]]+)\]|<([^<>]+)>|\"([^\"]+)\"|'([^']+)'"
    parts = [m for groups in re.findall(quoted, message or "") for m in groups if m]
    words = [re.findall(r"\w+", x) for x in parts]
    return any(a != b and len(a) > 1 and sorted(a) == sorted(b) for i, a in enumerate(words) for b in words[i + 1:])


def refine_inside(cwd, test, messages=()):
    """Nothing outside changes the result. Use the failure and the source to say what is random in there."""
    if any(same_items(m) for m in messages):
        return "unordered"
    for cause in ("random", "unordered"):
        if clues(cwd, test, cause):
            return cause
    return "timing" if clues(cwd, test, "wait") else "inside"


def experiment(lab, f, n, keep=None, again=False):
    """All runs for one condition. `again` takes new seeds and fewer runs."""
    if f in ("order", "random", "hash"):
        first = 2 + (max([r.level for r in lab.runs if r.factor == f] or [1]) - 1 if again else 0)
        for level in range(first, first + (max(5, n // 3) if again else n)):
            lab.go(f, level, keep)
    elif f in ("tz", "clock"):
        for level in lib.default_levels(f):
            if level != "UTC":
                lab.go(f, level, keep)
    elif f == "offline":
        lab.go(f, True, keep, 3)
    elif f == "copies":
        lab.go(f, 2, keep, max(3, n // 4))
    else:
        lab.go(f, True, keep, max(5, n // 3))


def experiments(lab, factors, args, keep=None):
    """Run every experiment once with `keep` (a list of tests) or the whole command."""
    lab.go("base", None, keep, max(4, args.runs // 2))
    for f in factors:
        if f != "order" or keep is None:
            experiment(lab, f, args.runs, keep)


def split(runs, test_id, alone=False):
    """{factor: outcomes} for one test: from the runs of the whole command, or
    from the runs that only started this test."""
    out = {}
    for r in runs:
        if r.keep == ([test_id] if alone else None):
            out.setdefault(r.factor, []).extend(outcomes([r], test_id))
    return out


def constant(rows):
    return len({failed for _, failed in rows}) < 2


def needs_others(lab, test_id):
    """The p value if only the other tests decide the result, else None.

    Used with --test: alone the test always gives one result, in the whole
    command it gives another one, and the same order always repeats it.
    """
    alone = [o for rows in split(lab.runs, test_id, True).values() for o in rows]
    whole = split(lab.runs, test_id)
    rows = [o for f in whole for o in whole[f]]
    if not alone or not constant(alone) or not any(x != alone[0][1] for _, x in rows):
        return None
    for level in dict.fromkeys(lv for lv, x in rows if x != alone[0][1]):
        lab.go("base" if level is None else "order", level, None, 2)
        break
    seen = {}
    for f in ("base", "order"):
        for level, x in split(lab.runs, test_id).get(f, []):
            seen.setdefault((f, level), set()).add(x)
    if any(len(v) > 1 for v in seen.values()):
        return None                   # the same order gave two results, so it is something else
    (ka, na), (kw, nw) = count(alone), count(rows)
    p = min(lib.fisher(ka, na, kw, nw), lib.fisher(kw, nw, ka, na))
    return p if p <= ENOUGH else None


def examine(lab, test_id, factors, args, focus):
    """All follow up runs for one flaky test. Returns the finding, or None if only the experiment itself failed."""
    repeatable = REPEATABLE - ({"random"} if lab.runner.name == "go" else set())
    order_runs = [r for r in lab.runs if r.factor == "order" and r.keep is None]
    every = [o for r in lab.runs if r.keep in (None, [test_id]) for o in outcomes([r], test_id)]
    can_pick = "subset" in lab.runner.can and test_id != lib.WHOLE
    data = split(lab.runs, test_id, focus)
    others = needs_others(lab, test_id) if args.test else None
    if others is not None:
        focus, order_runs = False, [r for r in lab.runs if r.factor == "order" and r.keep is None]
        kind, tests = suspects_of(order_runs, test_id)
        verdict = {"cause": "order", "factor": "order", "p": others, "also": [], "kind": kind, "tests": tests}
    elif leftover(every):
        verdict = {"cause": "leftover", "factor": "leftover", "p": None, "also": []}
    else:
        # Repeat one failing value of everything that seems to matter.
        for f in factors:
            rows = data.get(f, [])
            if f in REPEATABLE and any(x for _, x in rows) and not all(x for _, x in rows):
                level = next(lv for lv, failed in rows if failed)
                lab.go(f, level, [test_id] if focus else None, 3)

        def decide_now():
            shuffled = [r for r in lab.runs if r.factor == "order" and r.keep is None]
            return decide(test_id, split(lab.runs, test_id, focus), shuffled, repeatable, lab.runner.name == "pytest")

        def repeat(f):
            keep = [test_id] if focus else None
            now = split(lab.runs, test_id, focus)
            if f in ("tz", "clock"):      # the one zone or date that made the difference
                fails, total = count(now.get("base", []))
                odd = [level for level, x in now[f] if x != (2 * fails > total)]
                lab.go(f, odd[0], keep, 3)
            else:
                experiment(lab, f, args.runs, keep, again=True)
            lab.go("base", None, keep, 3)     # both sides, in turns, so a slow minute hits both
        verdict = settle(decide_now, repeat)
        if verdict["cause"] == "shared" and not lab.really_shared(test_id, [test_id] if focus else None):
            view = copy.copy(lab)
            view.runs = [r for r in lab.runs if r.factor != "copies"]
            rest = [o for rows in split(view.runs, test_id, focus).values() for o in rows]
            return None if constant(rest) else examine(view, test_id, [f for f in factors if f != "copies"], args, focus)
        order_runs = [r for r in lab.runs if r.factor == "order" and r.keep is None]
    if can_pick and not focus and not args.test:
        lab.go("base", None, [test_id], 5)
    alone = count(outcomes([r for r in lab.runs if r.keep == [test_id] and r.factor == "base"], test_id))
    if verdict["cause"] == "order" and can_pick:
        if not verdict["tests"]:      # more than one test is involved, cut the list down by halves
            normal = [r for r in lab.runs if r.factor == "base" and r.keep is None and "exact" in lab.runner.can]
            bad = next((r for r in order_runs + normal
                        if test_id in r.tests and r.tests[test_id].status == "fail"), None)
            if bad is not None and alone[1] and not alone[0]:
                def still_fails(part):
                    exact = "exact" in lab.runner.can
                    got = lab.go("order", None if exact else bad.level, part + [test_id])
                    return any(r.tests.get(test_id) and r.tests[test_id].status == "fail" for r in got)
                verdict["kind"], verdict["tests"] = "polluter", shrink(bad.before(test_id), still_fails)
        if verdict["tests"]:
            options = [(verdict["kind"], verdict["tests"])]
            if len(verdict["tests"]) == 1:
                # A test that passes alone was disturbed, one that fails alone misses something.
                kinds = ("helper", "polluter") if alone[1] and alone[0] == alone[1] else ("polluter", "helper")
                options += [(k, [t]) for k in kinds for t in rivals_of(order_runs, test_id, k)][:12]
                options.sort(key=lambda o: o[0] != kinds[0])
            pairs = []
            for kind, tests in options:
                pairs.append(pair_check(lab, test_id, tests, order_runs))
                if confirmed(kind, pairs[-1]):
                    break
            verdict["confirmed"] = confirmed(kind, pairs[-1])
            at = len(pairs) - 1 if verdict["confirmed"] else 0
            verdict["kind"], verdict["tests"], verdict["pair"] = options[at] + (pairs[at],)
    if verdict["cause"] == "inside":
        test = next(r.tests[test_id] for r in lab.runs if test_id in r.tests)
        verdict["cause"] = refine_inside(lab.runner.cwd, test, {
            r.tests[test_id].message for r in lab.runs if test_id in r.tests and r.tests[test_id].status == "fail"})
        verdict["by_elimination"] = True
    factor = verdict.get("factor")
    shown = split(lab.runs, test_id, focus)
    verdict["test"] = test_id
    verdict["alone"] = alone if alone[1] else None
    verdict["counts"] = {f: count(rows) for f, rows in shown.items() if rows}
    verdict["failing"] = {f: [str(lv) for lv in dict.fromkeys(lv for lv, x in rows if x)]
                          for f, rows in shown.items() if any(x for _, x in rows)}
    failing = verdict["failing"].get(factor)
    if factor in ("inside", "leftover", "serial") or (factor == "order" and not failing):
        verdict["pin"] = "none"       # the normal command shows it
    elif failing:
        verdict["pin"] = ",".join(["%s=%s" % kv for kv in lab.pinned.items() if kv[0] != factor] +
                                  [factor + ("" if factor in ("offline", "stress") else "=" + failing[0])])
    return verdict


def explain(lab, v, command):
    first = next((r.tests[v["test"]] for r in lab.runs if v["test"] in r.tests and r.tests[v["test"]].status == "fail"),
                 None)
    lines = [v["test"]]
    title = next(text for key, text in CAUSES.values() if key == v["cause"])
    if v.get("kind") == "helper":
        title = "test order: this test needs something that another test sets up"
    lines.append("  CAUSE: " + title)
    if first is not None and first.message:
        lines.append("  Error: " + lib.first_line(first.message))
    if v.get("tests"):
        what = {"polluter": "Changed by", "helper": "Only works after"}[v["kind"]]
        if v.get("confirmed") is False:
            what += " (not confirmed, more tests may be involved)"
        lines += ["  %s: %s" % (what, t) for t in v["tests"]]
    counts = v["counts"]

    def row(label, pair, note=""):
        return ["    " + label, "failed %d of %d" % tuple(pair), note]

    rows = []
    factor = v.get("factor")
    if factor in counts:
        levels = v["failing"].get(factor, [])
        note = "fails with: " + ", ".join(levels[:6]) if factor in ("tz", "clock") else ""
        rows.append(row(LABELS[factor], counts[factor], note))
    rest = [counts[f] for f in counts if f not in (factor, "serial")]
    if factor in LABELS and rest:
        rows.append(row({"order": "order fixed", "random": "seed fixed", "hash": "hash seed fixed", "tz": "always UTC",
                         "clock": "today", "offline": "with network", "stress": "normal speed", "copies": "one copy",
                         "serial": "as usual"}[factor], (sum(a for a, _ in rest), sum(b for _, b in rest))))
    elif factor in ("inside", "leftover"):
        rows.append(row("all runs together", (sum(a for a, _ in counts.values()), sum(b for _, b in counts.values()))))
    if v.get("alone"):
        rows.append(row("this test alone", v["alone"]))
    if v.get("pair"):
        a, b = ("that test first", "that test after") if len(v["tests"]) == 1 else ("those tests first", "those tests after")
        rows.append(row(a, v["pair"]["first"], "only these tests"))
        rows.append(row(b, v["pair"]["after"], "only these tests"))
    lines.append("  Evidence")
    widths = [max(len(r[i]) for r in rows) for i in (0, 1)]
    lines += [("%s  %s  %s" % (r[0].ljust(widths[0]), r[1].ljust(widths[1]), r[2])).rstrip() for r in rows]
    if v.get("p") is not None:
        lines.append("    chance that this is luck: %s" % ("below 1 in a million" if v["p"] < 1e-6 else "1 in %s"
                                                           % format(int(1 / max(v["p"], 1e-9)), ",")))
    if v.get("by_elimination"):
        lines.append("    found by ruling out the rest, so read the lines below before you fix it")
    calm = [LABELS[f] for f in counts if f not in (factor, "base", "serial") and not counts[f][0]]
    if calm and factor != "inside":
        lines.append("  No effect: " + ", ".join(calm))
    if v.get("also"):
        lines.append("  Also depends on: " + ", ".join(v["also"]))
    shown = clues(lab.runner.cwd, first, v["cause"]) if first is not None else []
    for t in v.get("tests", []):
        other = next((r.tests[t] for r in lab.runs if t in r.tests), None)
        if other is not None:
            shown += clues(lab.runner.cwd, other, v["cause"])
    if shown:
        lines.append("  Look here")
        lines += ["    " + s for s in shown]
    if v.get("pin") and v["pin"] != "none":
        lines.append("  Make it fail on demand: python3 flaky_run.py --runs 10 --pin '%s' --save before.json -- %s"
                     % (v["pin"], lib.quote(command)))
    lines.append("  Fix: " + ("Do the setup in a fixture or in the test itself, so that it also passes alone."
                              if v.get("kind") == "helper" else NEXT[v["cause"]]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test", action="append", default=[], help="only explain this test (repeat for more)")
    ap.add_argument("--runs", type=int, default=20, help="runs for each experiment that depends on luck (default 20)")
    ap.add_argument("--only", help="comma list of experiments: " + ", ".join(EXPERIMENTS))
    ap.add_argument("--skip", default="", help="comma list of experiments to leave out")
    ap.add_argument("--timeout", type=float, default=900, help="seconds for one run (default 900)")
    ap.add_argument("--runner", choices=sorted(lib.RUNNERS), help="set the test runner if the guess is wrong")
    ap.add_argument("--junit", help="where the command writes JUnit XML files (glob, {out} is a fresh folder)")
    ap.add_argument("--cwd", help="folder to run the command in")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="the test command, after --")
    args = ap.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    if not args.command:
        ap.error("no test command given, put it after --")
    if args.runs < 8:
        ap.error("--runs must be at least 8, fewer runs cannot tell a cause from luck")
    wanted = [x.strip() for x in args.only.split(",")] if args.only else list(EXPERIMENTS)
    leave = {x.strip() for x in args.skip.split(",") if x.strip()}
    for x in wanted + sorted(leave):
        if x not in EXPERIMENTS:
            ap.error("unknown experiment '%s'" % x)
    runner = lib.make_runner(args.command, args.cwd, args.runner, args.junit)
    factors, skipped = lib.available(runner, [f for f in wanted if f not in leave])
    lab, started = Lab(runner, args), time.time()
    try:
        focus = bool(args.test) and "subset" in runner.can
        many = [f for f in factors if f != "serial"]
        if focus:                     # one test alone is much faster than the whole command
            for t in args.test:
                experiments(lab, many, args, [t])
            lab.go("base", None, None, 5)
            still = [t for t in args.test if constant([o for rows in split(lab.runs, t, True).values() for o in rows])]
            if still and "order" in many:
                experiment(lab, "order", args.runs)
            if [t for t in still if needs_others(lab, t) is None]:
                experiments(lab, [f for f in many if f != "order"], args)    # nothing found alone, so take all tests
        else:
            experiments(lab, many, args)
        shaky = [t for t, (f, n, _) in lib.tally(lab.runs).items() if 0 < f]
        if "serial" in factors and any(count(split(lab.runs, t, False).get("base", []))[0] for t in shaky):
            experiment(lab, "serial", max(24, args.runs * 3 // 2))
    except FileNotFoundError as exc:
        ap.error("cannot start the command: %s" % exc)
    totals = lib.tally([r for r in lab.runs if r.keep is None or (focus and len(r.keep) == 1)])
    unknown = [t for t in args.test if t not in totals]
    if unknown:
        lib.progress("\n")
        ap.error("no such test in the results: %s. Seen: %s" % (unknown[0], ", ".join(list(totals)[:8])))
    names = args.test or list(totals)
    if len(totals) > 1 and not args.test:
        names = [t for t in names if t != lib.WHOLE]
    findings, broken = [], []
    for t in names:
        f, n, _ = totals[t]
        if f == n:
            broken.append(t)
        elif f:
            varies = not constant([o for rows in split(lab.runs, t, True).values() for o in rows])
            found = examine(lab, t, factors, args, focus and varies)
            if found:
                findings.append(found)
            else:
                totals[t][0] = 0
    lib.progress("\n")
    seconds = time.time() - started
    healthy = [t for t in names if not totals[t][0]]
    if args.json:
        print(json.dumps({"tool": "why_flaky", "format": 1, "command": args.command, "runner": runner.name,
                          "runs": len(lab.runs) + lab.checks, "skipped": skipped, "healthy": healthy, "broken": broken,
                          "findings": findings}, indent=1))
    else:
        print("%d runs of: %s   (%s, %.0f s)" % (len(lab.runs) + lab.checks, lib.quote(args.command), runner.name, seconds))
        if skipped:
            print("Not possible here: %s" % ", ".join(skipped))
        for v in findings:
            print("\n" + explain(lab, v, args.command))
        for t in broken:
            print("\n%s\n  Failed in every run. That is a normal bug, not a flaky test." % t)
        print("\n%d flaky, %d broken, %d healthy" % (len(findings), len(broken), len(healthy)))
    return 1 if findings or broken else 0


if __name__ == "__main__":
    sys.exit(main())
