#!/usr/bin/env python3
"""Read a diff and point at changes that hide a flaky test instead of fixing it.

  python3 check_fix.py                        # uncommitted changes in this git repository
  python3 check_fix.py --base origin/main     # everything on this branch
  git diff | python3 check_fix.py -           # any diff

It looks at added lines in tests and test settings: fixed sleeps, retries,
skipped tests, longer timeouts, a pinned order, seed or worker count, and
assertions that disappeared. A line with the comment `flaky-ok: reason` is
accepted. Exit code: 0 nothing found, 1 something to explain or change, 2 wrong
usage. Python 3.9+, standard library only.
"""
import argparse
import json
import re
import subprocess
import sys

TEST_FILE = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e|testing)/|(^|/)test_[^/]*$|[_.-](test|spec|tests)\.[a-z]+$"
                       r"|(Test|Tests|IT|Spec)\.(java|kt|scala|groovy|cs)$|(^|/)conftest\.py$", re.I)
SETTINGS = re.compile(r"\.(ya?ml|toml|ini|cfg|json|xml|gradle|kts|properties)$|\.config\.[cm]?[jt]s$|(^|/)(Makefile|tox\.ini)$")
ASSERTION = re.compile(r"\bassert|\bexpect\(|\.should\(|t\.(Error|Fatal)|\brequire\.|assert_eq!|assert!")
RULES = [
    ("sleep", "test",
     r"\btime\.sleep\(|\basyncio\.sleep\(\s*[\d.]*[1-9]|Thread\.sleep\(|\btime\.Sleep\(|thread::sleep\(|waitForTimeout\("
     r"|cy\.wait\(\s*\d|setTimeout\(\s*(r|res|resolve|done)\b|(?<!asyncio\.)\bsleep\s*\(\s*\d|\bdelay\(\s*\d",
     "A fixed wait is right only by luck. Wait for the event itself, with a deadline as the upper limit."),
    ("retry", "both",
     r"retryTimes\(|mark\.flaky|@flaky|--reruns|\breruns\s*=|RetryingTest|@RepeatedIfExceptionsTest|rerunFailingTestsCount"
     r"|\bretries\s*[:=](?!\s*0\b)|\bretry\s*:(?!\s*0\b)|--retries[ =](?!0\b)|--retry[ =](?!0\b)|--flake-attempts",
     "A retry hides the failure, also when the bug is in the product. Fix the cause and remove the retry."),
    ("skip", "test",
     r"mark\.skip|pytest\.skip\(|mark\.xfail|unittest\.skip|\b(it|test|describe)\.(skip|fixme|todo)\b|\bx(it|test|describe)\("
     r"|\bt\.Skip(f|Now)?\(|@Disabled|@Ignore\b|#\[ignore",
     "A skipped test proves nothing. If it must leave the main run for now, use quarantine with an issue and an owner."),
    ("pinned", "both",
     r"no:randomly|randomly[_-]dont[_-]reorganize|shuffle[=: ]+(off|false)|@TestMethodOrder|@Order\(|mark\.order\("
     r"|PYTHONHASHSEED|--runInBand|--maxWorkers[= ]1\b|test-threads[= ]1\b|workers\s*:\s*1\b|--no-file-parallelism"
     r"|describe\.serial|#\[serial",
     "This pins the condition under which the test passes. The shared state or the wrong expectation is still there."),
]
TIME_WORDS = re.compile(r"time_?out|deadline|within|atMost|wait|sleep|delay|patience|retr", re.I)
NUMBER = re.compile(r"(?<![\w.])\d[\d_]*(?:\.\d+)?")


def is_test(path):
    return bool(TEST_FILE.search(path))


def parse_diff(text):
    """Yield (path, new line number, sign, content) for every changed line."""
    path, line = "", 0
    for raw in text.splitlines():
        if raw.startswith("+++ "):
            path = re.sub(r"^b/", "", raw[4:].split("\t")[0])
        elif raw.startswith("--- ") or raw.startswith("diff "):
            continue
        elif raw.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", raw)
            line = int(m.group(1)) if m else 0
        elif raw.startswith("+"):
            yield path, line, "+", raw[1:]
            line += 1
        elif raw.startswith("-"):
            yield path, line, "-", raw[1:]
        elif raw.startswith(" ") or raw == "":
            line += 1


def bigger_number(old, new):
    """True if both lines are the same apart from a number that grew."""
    a, b = NUMBER.findall(old), NUMBER.findall(new)
    if len(a) != len(b) or NUMBER.sub("#", old).strip() != NUMBER.sub("#", new).strip():
        return False
    return any(float(y.replace("_", "")) > float(x.replace("_", "")) for x, y in zip(a, b))


def check(text):
    found, removed, asserts = [], {}, {}
    rows = list(parse_diff(text))
    for path, line, sign, content in rows:
        if sign == "-":
            removed.setdefault(path, []).append(content)
        if is_test(path) and ASSERTION.search(content):
            asserts.setdefault(path, [0, 0])[sign == "+"] += 1
    for path, line, sign, content in rows:
        if sign == "-" or "flaky-ok:" in content or not (is_test(path) or SETTINGS.search(path)):
            continue
        old_lines = [x.strip() for x in removed.get(path, [])]
        if content.strip() in old_lines:                    # only moved
            continue
        hit = None
        for name, where, pattern, advice in RULES:
            if re.search(pattern, content) and (where == "both" or is_test(path)):
                hit = (name, advice)
                break
        if TIME_WORDS.search(content) and any(bigger_number(o, content.strip()) for o in old_lines):
            hit = ("longer wait", "A bigger number makes the failure rarer, not impossible. Say why the old limit was "
                                  "wrong, or wait for the event itself.")
        if hit:
            found.append({"file": path, "line": line, "kind": hit[0], "code": content.strip()[:160], "advice": hit[1]})
    for path, (minus, plus) in asserts.items():
        if minus > plus:
            found.append({"file": path, "line": 0, "kind": "fewer checks", "code": "%d assertions removed, %d added"
                          % (minus, plus), "advice": "A test that checks less fails less. Keep the check or explain why it was wrong."})
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("diff", nargs="?", help="a diff file, or - for standard input (default: ask git)")
    ap.add_argument("--base", help="compare the branch with this commit or branch")
    ap.add_argument("--cwd", default=".", help="folder of the git repository")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    if args.diff == "-":
        text = sys.stdin.read()
    elif args.diff:
        try:
            with open(args.diff, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            ap.error(str(exc))
    else:
        what = ["--merge-base", args.base] if args.base else ["HEAD"]
        got = subprocess.run(["git", "-C", args.cwd, "diff", "--no-color", "--no-ext-diff"] + what, capture_output=True,
                             text=True, errors="replace")
        if got.returncode:
            ap.error("git diff failed: " + got.stderr.strip())
        text = got.stdout
    found = check(text)
    if args.json:
        print(json.dumps(found, indent=1))
    else:
        for f in found:
            print("%s%s  [%s]  %s\n    %s" % (f["file"], ":%d" % f["line"] if f["line"] else "", f["kind"], f["code"],
                                              f["advice"]))
        print("%d change%s that may hide a flaky test" % (len(found), "" if len(found) == 1 else "s"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
