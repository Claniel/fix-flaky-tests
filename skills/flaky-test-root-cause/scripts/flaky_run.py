#!/usr/bin/env python3
"""Run a test command many times and list the tests that fail only sometimes.

  python3 flaky_run.py --runs 30 -- pytest tests
  python3 flaky_run.py --runs 50 --vary all --save before.json -- npx jest
  python3 flaky_run.py --runs 30 -- go test ./...
  python3 flaky_run.py --runs 5 --pin order=7,tz=UTC -- pytest tests        # replay
  python3 flaky_run.py --junit 'build/test-results/**/*.xml' -- ./gradlew test --rerun

Between the runs it changes the things that make tests flaky (--vary):

  order   random test order          random   seed for random numbers
  hash    PYTHONHASHSEED             tz       time zone (26 hours apart)
  clock   leap day, year end, ...    offline  no network
  stress  one CPU shared with busy loops      copies   two copies at the same moment

The default is order,random,hash,tz. Every failure is printed with the exact
conditions, so it can be repeated. Exit code: 0 nothing failed, 1 something
failed, 2 wrong usage. Python 3.9+, standard library only.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import flakylib as lib

DEFAULT_VARY = ("order", "random", "hash", "tz")
ALL_VARY = DEFAULT_VARY + ("clock", "offline", "stress", "copies")


def parse_vary(text):
    names = [n.strip() for n in text.split(",") if n.strip()]
    if names == ["all"]:
        return list(ALL_VARY)
    if names == ["none"]:
        return []
    for n in names:
        if n not in ALL_VARY:
            raise ValueError("unknown condition '%s', choose from: all, none, %s" % (n, ", ".join(ALL_VARY)))
    return names


def run_many(runner, count, vary, pin, seed=0, jobs=1, timeout=900, max_seconds=None):
    """Run `count` times with the conditions of the schedule. Returns a list of lib.Run."""
    conds = []
    for i in range(count):
        cond = lib.schedule(vary, i, seed)
        cond.update(pin)
        conds.append(cond)
    started, runs = time.time(), []

    def one(cond):
        if max_seconds and time.time() - started > max_seconds:
            return []
        got = lib.execute(runner, cond, timeout=timeout)
        lib.progress("F" if any(t.status == "fail" for r in got for t in r.tests.values()) else ".")
        return got

    if jobs > 1:
        with ThreadPoolExecutor(jobs) as pool:
            for got in pool.map(one, conds):
                runs += got
    else:
        for cond in conds:
            runs += one(cond)
    lib.progress("\n")
    return runs


def summarize(runs):
    rows = []
    for test_id, (fails, total, first) in lib.tally(runs).items():
        low, high = lib.rate_range(fails, total)
        rows.append({"test": test_id, "failures": fails, "runs": total, "rate": fails / total if total else 0,
                     "low": low, "high": high,
                     "verdict": "healthy" if not fails else "BROKEN" if fails == total else "FLAKY",
                     "first": first})
    return sorted(rows, key=lambda r: (r["verdict"] == "healthy", r["verdict"] == "BROKEN", -r["rate"]))


def report(args, runner, runs, rows, vary, skipped, seconds):
    out = ["%d runs of: %s   (%s, %.0f s)" % (len(runs), lib.quote(args.command), runner.name, seconds),
           "Changed between runs: %s" % (", ".join(vary) or "nothing")]
    if args.pin:
        out.append("Pinned: %s" % args.pin)
    if skipped:
        out.append("Not possible here: %s" % ", ".join(skipped))
    out.append("")
    bad = [r for r in rows if r["failures"]]
    if bad:
        always = "EVERY RUN" if args.pin else "BROKEN"
        out.append(lib.table([[r["test"], r["failures"], r["runs"], lib.percent(r["rate"]),
                               "%s to %s" % (lib.percent(r["low"]), lib.percent(r["high"])),
                               always if r["verdict"] == "BROKEN" else r["verdict"]] for r in bad],
                             ["TEST", "FAILED", "RUNS", "RATE", "95% RANGE", "VERDICT"]))
        out.append("")
    healthy = [r for r in rows if not r["failures"]]
    if healthy:
        fewest = min(r["runs"] for r in healthy)
        _, high = lib.rate_range(0, fewest)
        out.append("%d test%s never failed in %d runs. A test that fails in %s of the runs or more would have "
                   "shown up with 95%% certainty." % (len(healthy), "" if len(healthy) == 1 else "s", fewest,
                                                      lib.percent(high)))
    elif not bad:
        out.append("No single tests were seen. The command itself passed every time.")
    for r in bad:
        run = r["first"]
        out += ["", r["test"], "  " + lib.first_line(run.tests[r["test"]].message or "failed")]
        out.append("  repeat it: python3 flaky_run.py --runs 5 %s-- %s"
                   % ("--pin '%s' " % pins(run.cond) if run.cond else "--vary none ", lib.quote(args.command)))
    if any(r["verdict"] == "FLAKY" for r in bad):
        out += ["", "Next: why_flaky.py (skill flaky-test-root-cause) names the cause of each flaky test."]
    if any(r["verdict"] == "BROKEN" for r in bad):
        out += ["", "EVERY RUN is good news here: with these conditions you can repeat the failure on demand."
                if args.pin else "BROKEN means it failed in every run. That is a normal bug, not a flaky test."]
    return "\n".join(out)


def pins(cond):
    return ",".join(k if v is True else "%s=%s" % (k, v) for k, v in cond.items())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=30, help="how often to run the command (default 30)")
    ap.add_argument("--vary", default=None, help="comma list of conditions, or all, or none "
                                                 "(default order,random,hash,tz, with --pin nothing)")
    ap.add_argument("--pin", default="", help="fixed conditions, for example order=7,tz=UTC,stress")
    ap.add_argument("--jobs", type=int, default=1, help="runs at the same time (default 1, because tests that "
                                                        "share a port or a file disturb each other)")
    ap.add_argument("--timeout", type=float, default=900, help="seconds for one run (default 900)")
    ap.add_argument("--max-minutes", type=float, help="start no new run after this time")
    ap.add_argument("--seed", type=int, default=0, help="start value for the schedule of conditions")
    ap.add_argument("--runner", choices=sorted(lib.RUNNERS), help="set the test runner if the guess is wrong")
    ap.add_argument("--junit", help="where the command writes JUnit XML files (glob, {out} is a fresh folder)")
    ap.add_argument("--cwd", help="folder to run the command in")
    ap.add_argument("--save", help="write all runs to this JSON file (prove_fix.py needs it)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="the test command, after --")
    args = ap.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    if not args.command:
        ap.error("no test command given, put it after --")
    if args.runs < 1 or args.jobs < 1:
        ap.error("--runs and --jobs must be at least 1")
    try:
        pin = lib.parse_pins(args.pin)
        wanted = parse_vary(args.vary) if args.vary is not None else [] if args.pin else list(DEFAULT_VARY)
    except ValueError as exc:
        ap.error(str(exc))
    runner = lib.make_runner(args.command, args.cwd, args.runner, args.junit)
    vary, skipped = lib.available(runner, [n for n in wanted if n not in pin])
    if args.jobs > 1 and ({"stress", "copies"} & (set(vary) | set(pin))):
        ap.error("--jobs cannot be combined with stress or copies, the runs would disturb each other")
    started = time.time()
    try:
        runs = run_many(runner, args.runs, vary, pin, args.seed, args.jobs, args.timeout,
                        args.max_minutes * 60 if args.max_minutes else None)
    except FileNotFoundError as exc:
        ap.error("cannot start the command: %s" % exc)
    seconds = time.time() - started
    rows = summarize(runs)
    data = {"tool": "flaky_run", "format": 1, "command": args.command, "runner": runner.name, "vary": vary,
            "pin": pin, "seed": args.seed,
            "summary": [{k: v for k, v in r.items() if k != "first"} for r in rows],
            "runs": [r.as_dict() for r in runs]}
    if args.save:
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
    if args.json:
        print(json.dumps(data, indent=1))
    else:
        print(report(args, runner, runs, rows, vary, skipped if args.vary else [], seconds))
    return 1 if any(r["failures"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
