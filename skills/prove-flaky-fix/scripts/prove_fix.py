#!/usr/bin/env python3
"""Decide with numbers whether a flaky test is really fixed.

  python3 prove_fix.py need --before 3/50              # how many green runs do I need?
  python3 prove_fix.py need --rate 2%
  python3 prove_fix.py compare --before 3/50 --after 0/150
  python3 prove_fix.py run --before before.json -- pytest tests
  python3 prove_fix.py run --before before.json --test 'tests/test_a.py::test_x' -- pytest tests
  python3 prove_fix.py table

`run` reads the file that `flaky_run.py --save before.json` wrote before the
fix, works out how many runs are needed, repeats the same conditions (same
orders, seeds, zones, slow machine and so on) on the fixed code, and compares.

Exit code: 0 proven, 1 not proven or still failing, 2 wrong usage.
Python 3.9+, standard library only.
"""
import argparse
import json
import re
import sys

import flakylib as lib


def parse_ratio(text):
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", text)
    if not m or int(m.group(2)) == 0 or int(m.group(1)) > int(m.group(2)):
        raise argparse.ArgumentTypeError("write it as failures/runs, for example 3/50")
    return int(m.group(1)), int(m.group(2))


def parse_rate(text):
    m = re.match(r"^\s*(\d*\.?\d+)\s*(%?)\s*$", text)
    value = float(m.group(1)) / (100 if m.group(2) else 1) if m else 0
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError("write it as 0.02 or 2%")
    return value


def parse_confidence(text):
    value = parse_rate(text if "%" in text or float(text) <= 1 else text + "%")
    if not 0.5 <= value < 1:
        raise argparse.ArgumentTypeError("confidence must be at least 50% and below 100%")
    return value


def green_runs(fails, runs, confidence):
    """Green runs that are enough after `fails` of `runs` failed before.

    Two questions, the stricter answer wins: could the old failure rate stay
    hidden that long, and is the difference to before significant although the
    old rate is only an estimate?
    """
    by_rate = lib.runs_needed(fails / runs, confidence)
    by_fisher = lib.runs_to_prove(fails, runs, 1 - confidence)
    return max(by_rate, by_fisher or by_rate), by_rate, by_fisher


def judge(before, after, confidence):
    """(verdict, p value) for one test. before and after are (failures, runs)."""
    if after[1] == 0:
        return "NOT RUN", 1.0
    if before[0] == 0:
        return ("NEW FAILURE", 1.0) if after[0] else ("healthy", 1.0)
    p = lib.fisher(before[0], before[1], after[0], after[1])
    if after[0]:
        return "STILL FAILS", p
    enough = p <= 1 - confidence and after[1] >= lib.runs_needed(before[0] / before[1], confidence)
    return ("PROVEN" if enough else "TOO FEW RUNS"), p


def luck(p):
    return "below 1 in a million" if p < 1e-6 else "1 in %s" % format(round(1 / p), ",") if p < 0.1 else lib.percent(p)


def results_for(runs, test_id):
    """(failures, runs) of a test. If it was split into cases ("test_a" became
    "test_a[1]" and "test_a[2]"), a run fails when one of the cases fails."""
    fails = total = 0
    for run in runs:
        got = [t.status for t in run.tests.values() if t.id == test_id]
        got = got or [t.status for t in run.tests.values() if t.id.startswith(tuple(test_id + c for c in "[({/"))]
        got = [x for x in got if x != "skip"]
        total += bool(got)
        fails += "fail" in got
    return fails, total


def cmd_table(args):
    rows = []
    for rate in (0.5, 0.3, 0.2, 0.1, 0.05, 0.02, 0.01, 0.001):
        rows.append([lib.percent(rate), lib.percent((1 - rate) ** 10)] +
                    [format(lib.runs_needed(rate, c), ",") for c in (0.95, 0.99, 0.999)])
    print("Green runs in a row before you may say 'fixed'\n")
    print(lib.table(rows, ["FAILS IN", "10 GREEN RUNS BY LUCK", "95% SURE", "99% SURE", "99.9% SURE"]))
    print("\nA test that fails with probability p passes n times in a row by luck with (1 - p)^n.")
    return 0


def cmd_need(args):
    sure = lib.percent(args.confidence)
    if args.rate:
        n = lib.runs_needed(args.rate, args.confidence)
        print("A test that fails in %s of the runs needs %d green runs in a row to be %s sure." %
              (lib.percent(args.rate), n, sure))
        print("With 10 green runs the chance of pure luck is still %s." % lib.percent((1 - args.rate) ** 10))
        return 0
    fails, runs = args.before
    if fails == 0:
        print("It never failed in %d runs, so a fix cannot be measured. Make it fail first "
              "(more runs, --vary all, stress)." % runs)
        return 1
    n, by_rate, by_fisher = green_runs(fails, runs, args.confidence)
    low, high = lib.rate_range(fails, runs)
    print("Before: %d of %d failed (%s, the true rate is somewhere from %s to %s)." %
          (fails, runs, lib.percent(fails / runs), lib.percent(low), lib.percent(high)))
    print("Needed: %d green runs under the same conditions to be %s sure." % (n, sure))
    print("  %d so that the old rate cannot hide by luck, %s because the old rate is only an estimate "
          "(Fisher exact test)." % (by_rate, by_fisher))
    if n > 30:
        print("Shorter way: make it fail more often first. After 10 failures in 10 runs, %d green runs are enough." %
              green_runs(10, 10, args.confidence)[0])
    return 0


def cmd_compare(args):
    verdict, p = judge(args.before, args.after, args.confidence)
    if args.before[0] == 0:
        print("NOTHING TO PROVE: it never failed before the fix, so the comparison says nothing.")
        return 1
    print("Before: %d of %d failed. After: %d of %d failed." % (args.before + args.after))
    print("Chance to see this if nothing was fixed: %s (Fisher exact test)." % luck(p))
    print(verdict)
    if verdict == "TOO FEW RUNS":
        n = green_runs(args.before[0], args.before[1], args.confidence)[0]
        print("You need %d green runs, you have %d." % (n, args.after[1]))
    return 0 if verdict == "PROVEN" else 1


def cmd_run(args):
    try:
        with open(args.before_file, encoding="utf-8") as fh:
            old = json.load(fh)
        before = {r["test"]: (r["failures"], r["runs"]) for r in old["summary"]}
        vary, pin, seed, old_runs = old["vary"], old["pin"], old["seed"], len(old["runs"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        args.parser.error("%s is not a file from flaky_run.py --save (%s)" % (args.before_file, exc))
    targets = args.test or [t for t, (f, _) in before.items() if f and t != lib.WHOLE] or \
        [t for t, (f, _) in before.items() if f]
    for t in targets:
        if t not in before:
            print("%s is not in %s. Tests in it: %s" % (t, args.before_file, ", ".join(list(before)[:8])))
            return 2
        if not before[t][0]:
            print("%s never failed in %s, so there is nothing to compare with. Repeat the failure first "
                  "(why_flaky.py prints the command)." % (t, args.before_file))
            return 2
    if not targets:
        print("No test failed before the fix, so there is nothing to prove.")
        return 1
    # Some conditions start two copies, so count starts of the schedule, not results.
    need = max(green_runs(before[t][0], before[t][1], args.confidence)[0] for t in targets)
    starts = max(need, len({json.dumps(r["cond"], sort_keys=True) for r in old["runs"] if not r.get("copy")}))
    if args.max_runs and starts > args.max_runs:
        print("%d runs are needed, --max-runs allows %d. The answer may be TOO FEW RUNS." % (starts, args.max_runs))
        starts = args.max_runs
    runner = lib.make_runner(args.command, args.cwd, args.runner or old.get("runner"), args.junit)
    runs = []
    for i in range(starts):
        cond = lib.schedule(vary, i, seed)
        cond.update(pin)
        got = lib.execute(runner, cond, timeout=args.timeout)
        lib.progress("F" if any(t.status == "fail" for r in got for t in r.tests.values()) else ".")
        runs += got
    lib.progress("\n")
    after = {t: results_for(runs, t) for t in targets}
    rows, bad, failed = [], False, lib.tally(runs)
    for t in targets:
        verdict, p = judge(before[t], after[t], args.confidence)
        bad |= verdict != "PROVEN"
        rows.append([t, "%d/%d" % before[t], "%d/%d" % after[t], luck(p), verdict])
    for t, (f, n, _) in failed.items():
        if f and not any(t == b or t.startswith(b) for b in targets) and not before.get(t, (0, 0))[0]:
            rows.append([t, "%d/%d" % before.get(t, (0, 0)), "%d/%d" % (f, n), "", "NEW FAILURE"])
            bad = True
    print("%d runs before the fix, %d after, same conditions: %s\n" % (old_runs, len(runs), ", ".join(
        vary + ["%s=%s" % kv for kv in pin.items()]) or "nothing changed between runs"))
    print(lib.table(rows, ["TEST", "BEFORE", "AFTER", "LUCK", "VERDICT"]))
    for r in rows:
        first = failed.get(r[0], (0, 0, None))[2]
        if r[4] in ("STILL FAILS", "NEW FAILURE") and first:
            print("\n%s\n  %s" % (r[0], lib.first_line(first.tests[r[0]].message or "failed")))
    if any(r[4] == "NOT RUN" for r in rows):
        print("\nNOT RUN: the test is skipped, renamed or deleted. That is not a fix.")
    print("\n" + ("NOT PROVEN" if bad else "PROVEN: %s sure for every test above." % lib.percent(args.confidence)))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sure = {"type": parse_confidence, "default": 0.99, "help": "how sure you want to be (default 99%%)"}
    p = sub.add_parser("table", help="print the table of green runs")
    p.set_defaults(func=cmd_table)
    p = sub.add_parser("need", help="how many green runs are needed")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--before", type=parse_ratio, help="failures/runs before the fix")
    g.add_argument("--rate", type=parse_rate, help="failure rate, 0.02 or 2%%")
    p.add_argument("--confidence", **sure)
    p.set_defaults(func=cmd_need)
    p = sub.add_parser("compare", help="compare two counts")
    p.add_argument("--before", type=parse_ratio, required=True, help="failures/runs before the fix")
    p.add_argument("--after", type=parse_ratio, required=True, help="failures/runs after the fix")
    p.add_argument("--confidence", **sure)
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("run", help="run the fixed code under the same conditions and compare")
    p.add_argument("--before", dest="before_file", required=True, help="file from flaky_run.py --save")
    p.add_argument("--test", action="append", help="only prove this test (default: all that failed before)")
    p.add_argument("--max-runs", type=int, help="upper limit for the number of runs")
    p.add_argument("--timeout", type=float, default=900, help="seconds for one run (default 900)")
    p.add_argument("--runner", choices=sorted(lib.RUNNERS))
    p.add_argument("--junit", help="where the command writes JUnit XML files")
    p.add_argument("--cwd", help="folder to run the command in")
    p.add_argument("--confidence", **sure)
    p.add_argument("command", nargs=argparse.REMAINDER, help="the test command, after --")
    p.set_defaults(func=cmd_run, parser=p)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        if args.command[:1] == ["--"]:
            args.command = args.command[1:]
        if not args.command:
            ap.error("no test command given, put it after --")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
