#!/usr/bin/env python3
"""End to end check of one example project with real test tools.

  python3 tests/e2e/check_example.py pytest
  python3 tests/e2e/check_example.py javascript --command 'npx jest'

1. find:  flaky_run.py must list every planted flaky test and no healthy one
2. why:   why_flaky.py must name the right cause, and the right polluting test
3. focus: why_flaky.py --test must give the same answer for a single test
4. prove: prove_fix.py must accept the fixed code and refuse the unfixed code
5. log:   ci_flakes.py must read the failed tests from the normal output of the tool
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIND = os.path.join(ROOT, "skills/find-flaky-tests/scripts/flaky_run.py")
WHY = os.path.join(ROOT, "skills/flaky-test-root-cause/scripts/why_flaky.py")
PROVE = os.path.join(ROOT, "skills/prove-flaky-fix/scripts/prove_fix.py")
sys.path.insert(0, os.path.join(ROOT, "skills/flaky-tests-in-ci/scripts"))
import ci_flakes  # noqa: E402

# About ten planted tests depend on luck that nobody can pin (map order in Go,
# unseeded random data in Java, parallel tests in Playwright and so on). Each
# of them fails in at least half of the runs, so 26 runs miss one with a chance
# of at most 0.5 ** 26 = 1.5e-8, and any of the ten with 1.5e-7. That is less
# than one in a million. All others follow the seeds and conditions, and the
# schedule of 26 runs always contains the ones that they need. For a shared port
# or file it starts two copies together 6 times, and each test holds its port or
# file much longer than the two copies can drift apart.
# A cause is only named when the chance that the difference is luck is below
# 1e-4 after a second look (settle() in why_flaky.py), and most reach 1e-6.
RUNS = 26


def call(script, *args):
    print("$ python3 %s %s" % (os.path.relpath(script, ROOT), shlex.join(args)), flush=True)
    started = time.time()
    done = subprocess.run([sys.executable, script, *args], stdout=subprocess.PIPE, text=True)
    print("  %.0f s, exit code %d" % (time.time() - started, done.returncode), flush=True)
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("example")
    ap.add_argument("--command", help="test command, default from expected.json")
    ap.add_argument("--steps", default="find,why,focus,prove,log")
    ap.add_argument("--ignore", default="", help="comma list of causes this machine cannot show")
    args = ap.parse_args()
    folder = os.path.join(ROOT, "examples", args.example)
    with open(os.path.join(folder, "expected.json"), encoding="utf-8") as fh:
        plan = json.load(fh)
    command = shlex.split(args.command) if args.command else plan["command"]
    ignored = {c for c in args.ignore.split(",") if c}
    expected = {t: x for t, x in plan["flaky"].items() if x["cause"] not in ignored}
    skipped = {t for t, x in plan["flaky"].items() if x["cause"] in ignored}
    flaky, fixed = os.path.join(folder, "flaky"), os.path.join(folder, "fixed")
    steps, problems, findings = args.steps.split(","), [], {}
    tmp, why_runs = tempfile.mkdtemp(), str(plan.get("why_runs", 20))

    if "find" in steps:
        out = call(FIND, "--runs", str(RUNS), "--vary", "all", "--cwd", flaky, "--save", tmp + "/all.json", "--",
                   *command)
        print(out.stdout)
        with open(tmp + "/all.json", encoding="utf-8") as fh:
            rows = {r["test"]: r for r in json.load(fh)["summary"]}
        for t in expected:
            if rows.get(t, {}).get("verdict") != "FLAKY":
                problems.append("find: missed %s (%s)" % (t, rows.get(t)))
        for t, r in rows.items():
            if r["failures"] and t not in expected and t not in skipped:
                problems.append("find: healthy test reported: %s %d/%d" % (t, r["failures"], r["runs"]))

    if "why" in steps:
        out = call(WHY, "--runs", why_runs, "--cwd", flaky, "--json", "--", *command)
        data = json.loads(out.stdout)
        findings = {f["test"]: f for f in data["findings"]}
        print("%d runs, not possible here: %s" % (data["runs"], ", ".join(data["skipped"]) or "nothing"))
        for t, want in expected.items():
            got = findings.get(t, {"cause": "not found"})
            ok = got["cause"] == want["cause"] and got.get("tests", []) == want.get("tests", [])
            print("  %s %s: %s %s %s" % ("ok " if ok else "BAD", t, got["cause"], got.get("tests") or "",
                                         got.get("counts")))
            if not ok:
                problems.append("why: %s should be %s, got %s %s" % (t, want, got["cause"], got.get("tests")))
        for t in list(findings) + data["broken"]:
            if t not in expected and t not in skipped:
                problems.append("why: healthy test reported: %s %s" % (t, findings.get(t)))

    if "focus" in steps:
        t, want = next(((t, x) for t, x in expected.items() if x["cause"] == "order"), list(expected.items())[-1])
        out = call(WHY, "--test", t, "--runs", why_runs, "--cwd", flaky, "--json", "--", *command)
        got = {f["test"]: (f["cause"], f.get("tests", [])) for f in json.loads(out.stdout)["findings"]}
        print("  %s" % got)
        if got != {t: (want["cause"], want.get("tests", []))}:
            problems.append("focus: %s should be %s, got %s" % (t, want, got))

    if "prove" in steps:
        groups = {}                   # tests that fail under the same conditions share their runs
        for t in expected:
            groups.setdefault(findings.get(t, {}).get("pin", "none"), []).append(t)
        for pin, tests in groups.items():
            before = tmp + "/before.json"
            names = [x for t in tests for x in ("--test", t)]
            # Under the right condition the failure is repeatable, so 8 runs are plenty.
            # A coin needs more: 24 runs without a failure happen once in 16 million times.
            how = ["--runs", "24", "--vary", "none"] if pin == "none" else ["--runs", "8", "--pin", pin]
            call(FIND, *how, "--cwd", flaky, "--save", before, "--", *command)
            good = call(PROVE, "run", "--before", before, *names, "--cwd", fixed, "--", *command)
            print(good.stdout)
            if good.returncode != 0:
                problems.append("prove: the fixed code was refused for %s" % ", ".join(tests))
            if good.stdout.count(" PROVEN") != len(tests):
                problems.append("prove: not every test was proven: %s" % ", ".join(tests))
        # One round with the broken code must be refused.
        bad = call(PROVE, "run", "--before", before, *names, "--cwd", flaky, "--", *command)
        print(bad.stdout)
        if bad.returncode != 1 or "NOT PROVEN" not in bad.stdout:
            problems.append("prove: the unfixed code was accepted for %s" % ", ".join(tests))

    if "log" in steps:
        print("$ %s   (until it fails, like in a CI job)" % shlex.join(command), flush=True)
        for _ in range(RUNS):                    # every example has a test that fails in half of the runs
            done = subprocess.run(command, cwd=flaky, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  errors="replace", env=dict(os.environ, CI="true", GITHUB_ACTIONS="true"))
            if done.returncode:
                break
        names = ci_flakes.failed_tests(done.stdout)
        print("  names in the log: %s" % names)
        short = [t.split(" > ")[-1] if " > " in t else re.split(r"::|#| ", t)[-1] for t in plan["flaky"]]
        if not names or any(not any(n.endswith(s) for s in short) for n in names):
            print(done.stdout)
            problems.append("log: failed tests in the output were read as %s" % names)

    print()
    for p in problems:
        print("FAILED " + p)
    print("%s: %d planted flaky tests, %d problems" % (args.example, len(expected), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
