#!/usr/bin/env python3
"""Stress the test files that a pull request adds or changes.

  python3 stress_changed.py --base origin/main -- pytest
  python3 stress_changed.py --base origin/main --runs 30 -- npx vitest run
  python3 stress_changed.py --base origin/main -- go test

The changed test files (for Go: their packages) are added to the command, which
then runs many times with changing order, seeds, time zones, a slow machine and
two copies at once. In GitHub Actions the result also goes into the job summary.

Exit code: 0 all fine or no test changed, 1 a changed test is flaky or broken,
2 wrong usage. Python 3.9+, standard library only.
"""
import argparse
import contextlib
import fnmatch
import io
import os
import subprocess
import sys

import flaky_run
import flakylib as lib

PATTERNS = {
    "pytest": ["test_*.py", "*_test.py"],
    "jest": ["*.test.*", "*.spec.*"],
    "vitest": ["*.test.*", "*.spec.*"],
    "playwright": ["*.spec.*", "*.test.*"],
    "go": ["*_test.go"],
    "maven": ["*Test.java", "*Tests.java", "Test*.java"],
    "cargo": ["*.rs"],                # only the files directly in tests/
}


def changed_files(base, cwd):
    got = subprocess.run(["git", "-C", cwd, "diff", "--name-only", "--relative", "-z", "--diff-filter=AMR", "--merge-base",
                          base, "HEAD"], capture_output=True, text=True)
    if got.returncode:
        raise RuntimeError("git diff failed: %s Fetch the full history (fetch-depth: 0)." % got.stderr.strip())
    return [f for f in got.stdout.split("\0") if f]


def select(files, patterns, runner=""):
    return [f for f in files if any(fnmatch.fnmatch(os.path.basename(f), p) for p in patterns)
            and (runner != "cargo" or os.path.basename(os.path.dirname(f)) == "tests")]


def add_files(command, runner, files):
    """The test command limited to these files."""
    if runner == "go":
        packages = sorted({"./" + os.path.dirname(f) if os.path.dirname(f) else "." for f in files})
        return [c for c in command if c != "./..."] + packages
    if runner == "maven":
        return command + ["-Dtest=" + ",".join(sorted({os.path.splitext(os.path.basename(f))[0] for f in files})),
                          "-Dsurefire.failIfNoSpecifiedTests=false"]
    if runner == "cargo":
        at = command.index("--") if "--" in command else len(command)
        names = [x for f in files for x in ("--test", os.path.splitext(os.path.basename(f))[0])]
        return command[:at] + names + command[at:]
    return command + files


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="branch or commit the pull request goes into")
    ap.add_argument("--runs", type=int, default=30, help="how often to run (default 30)")
    ap.add_argument("--vary", default="order,random,hash,tz,stress,copies", help="what to change between runs")
    ap.add_argument("--pattern", action="append", help="file name pattern of test files (default depends on the runner)")
    ap.add_argument("--max-minutes", type=float, default=15, help="start no new run after this time (default 15)")
    ap.add_argument("--timeout", type=float, default=300, help="seconds for one run (default 300)")
    ap.add_argument("--cwd", default=".", help="folder to run the command in")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="the test command, after --")
    args = ap.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        ap.error("no test command given, put it after --")
    runner = lib.detect_runner(command, args.cwd)
    patterns = args.pattern or PATTERNS.get(runner)
    if not patterns:
        ap.error("do not know the test files of this command, use --pattern")
    try:
        files = select(changed_files(args.base, args.cwd), patterns, runner)
    except RuntimeError as exc:
        ap.error(str(exc))
    if not files:
        print("No test file changed, nothing to stress.")
        return 0
    print("Changed test files: %s\n" % ", ".join(files), flush=True)
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        code = flaky_run.main(["--runs", str(args.runs), "--vary", args.vary, "--max-minutes", str(args.max_minutes),
                               "--timeout", str(args.timeout), "--cwd", args.cwd, "--"] + add_files(command, runner, files))
    print(text.getvalue())
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### Stress test of changed tests: %s\n\n```text\n%s\n```\n" % ("failed" if code else "passed",
                                                                                      text.getvalue().strip()))
    return code


if __name__ == "__main__":
    sys.exit(main())
