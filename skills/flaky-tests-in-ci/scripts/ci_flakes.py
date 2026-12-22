#!/usr/bin/env python3
"""List the tests that failed and then passed on the same commit in GitHub Actions.

  python3 ci_flakes.py owner/repo
  python3 ci_flakes.py owner/repo --days 30 --branch main --workflow ci.yml
  python3 ci_flakes.py owner/repo --json

Same commit, same workflow, one attempt red and another one green: the code did
not change, so something in the test or in the machine did. The script reads
the finished runs, finds such jobs, and takes the names of the failed tests
from the job logs (pytest, unittest, Jest, Vitest, Playwright, Go, Maven,
Gradle, cargo).

Needs a token to read logs: set GITHUB_TOKEN or GH_TOKEN, or be logged in with
the `gh` command line tool. Without a token it still lists the jobs and steps of
public repositories. The token is only sent to the API host and never printed.
GitHub keeps logs for 90 days by default.

Exit code: 0 nothing found, 1 flaky jobs found, 2 wrong usage or no access.
Python 3.9+, standard library only.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ")
FAILED_TEST = [
    re.compile(r"^(?:FAILED|ERROR) (\S+::.+?)(?: - .*)?$"),                                      # pytest summary
    re.compile(r"^(?:FAIL|ERROR): (test\w* \([\w.]+\))"),                                        # unittest
    re.compile(r"^\s*--- FAIL: (\S+) \("),                                                       # go test
    re.compile(r"^test (\S+)(?: - should panic)? \.\.\. FAILED"),                                # cargo test
    re.compile(r"^\[ERROR\]\s+([\w.$]+\.\w+)(?:\(.*?\))?:\d+ "),                                 # Maven Surefire summary
    re.compile(r"^(\w[\w.$]* > .+?) FAILED$"),                                                   # Gradle
    re.compile(r"^\s*\d+\) ((?:\[[^\]]+\] › )?\S+\.[cm]?[jt]sx?:\d+:\d+ › .+?)(?: ─+)?\s*$"),    # Playwright
    re.compile(r"^\s*(?:FAIL|×)\s+((?:\|[^|]+\|\s+)?\S+\.[cm]?[jt]sx? > .+?)(?: \d+ms)?$"),      # Vitest
    re.compile(r"^\s*● (.+ › .+|(?!Console|Test suite failed).+)$"),                             # Jest
]


class NoAccess(Exception):
    pass


class Api:
    """Small GitHub REST client."""

    def __init__(self, base, token):
        self.base, self.token = base.rstrip("/"), token

    def get(self, path, raw=False):
        request = urllib.request.Request(self.base + path, headers={
            "Accept": "application/vnd.github+json", "User-Agent": "fix-flaky-tests", "X-GitHub-Api-Version": "2022-11-28"})
        if self.token:
            # Unredirected: logs are served by another host, which must not see the token.
            request.add_unredirected_header("Authorization", "Bearer " + self.token)
        with urllib.request.urlopen(request, timeout=60) as answer:
            body = answer.read()
        return body.decode("utf-8", "replace") if raw else json.loads(body)

    def pages(self, path, key, limit):
        out, page = [], 1
        while len(out) < limit:
            rows = self.get("%s%sper_page=100&page=%d" % (path, "&" if "?" in path else "?", page))[key]
            out += rows
            if len(rows) < 100:
                break
            page += 1
        return out[:limit]


def find_token():
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    if shutil.which("gh"):
        got = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        if got.returncode == 0:
            return got.stdout.strip()
    return None


def failed_tests(log):
    """Names of the failed tests in a job log, in order, without doubles."""
    names = []
    for line in log.splitlines():
        line = ANSI.sub("", STAMP.sub("", line)).rstrip()
        line = re.sub(r"^##\[error\]", "", line)
        for pattern in FAILED_TEST:
            m = pattern.match(line)
            if m:
                name = m.group(1).strip()
                if name not in names:
                    names.append(name)
                break
    # A Go subtest also fails its parent, only the subtest is interesting.
    return [n for n in names if not any(other.startswith(n + "/") for other in names)]


def changed_mind(attempts):
    """Jobs that failed in one attempt and passed in another one on the same commit.

    attempts: list of (label, jobs). Returns {job name: [failed jobs]}.
    """
    failed, passed = {}, set()
    for _, jobs in attempts:
        for job in jobs:
            if job["conclusion"] == "failure":
                failed.setdefault(job["name"], []).append(job)
            elif job["conclusion"] == "success":
                passed.add(job["name"])
    return {name: jobs for name, jobs in failed.items() if name in passed}


def collect(api, repo, runs, max_logs, note):
    """Returns (flakes, commits looked at). A flake has job, test, commit, date and url."""
    groups = {}
    for run in runs:
        # Pull request runs test a merge commit, so the base can differ. Compare those only with themselves.
        own = run["event"].startswith("pull_request") or run["event"] == "workflow_run"
        groups.setdefault((run["workflow_id"], run["head_sha"], run["id"] if own else None), []).append(run)
    flakes, logs = [], 0
    for (_, sha, _), same in groups.items():
        again = any(r["run_attempt"] > 1 for r in same)
        if not again and len({r["conclusion"] for r in same} & {"success", "failure"}) < 2:
            continue
        attempts = []
        for run in same:
            for n in range(1, run["run_attempt"] + 1):
                try:
                    jobs = api.pages("/repos/%s/actions/runs/%d/attempts/%d/jobs" % (repo, run["id"], n), "jobs", 1000)
                except urllib.error.HTTPError as exc:
                    if exc.code in (404, 410):
                        continue                      # old attempts are deleted after a while
                    raise
                attempts.append((n, jobs))
        for name, jobs in changed_mind(attempts).items():
            seen = {j["id"]: j for j in jobs}         # a later attempt repeats the jobs that were not started again
            for job in seen.values():
                tests = []
                if api.token and logs < max_logs:
                    logs += 1
                    try:
                        tests = failed_tests(api.get("/repos/%s/actions/jobs/%d/logs" % (repo, job["id"]), raw=True))
                    except urllib.error.HTTPError as exc:
                        note("log of job %d is not available (HTTP %d)" % (job["id"], exc.code))
                step = next((s["name"] for s in job.get("steps") or [] if s["conclusion"] == "failure"), "")
                for test in tests or [None]:
                    flakes.append({"workflow": same[0]["name"], "job": name, "step": step, "test": test, "commit": sha,
                                   "date": (job.get("completed_at") or "")[:10], "url": job.get("html_url", "")})
    return flakes, len(groups)


def summarize(flakes):
    rows = {}
    for f in flakes:
        key = (f["test"] or "(step) %s" % (f["step"] or "?"), f["job"])
        row = rows.setdefault(key, {"test": f["test"], "step": f["step"], "job": f["job"], "workflow": f["workflow"],
                                    "times": 0, "commits": set(), "last": "", "url": ""})
        row["times"] += 1
        row["commits"].add(f["commit"])
        if f["date"] >= row["last"]:
            row["last"], row["url"] = f["date"], f["url"]
    out = sorted(rows.values(), key=lambda r: (r["test"] is None, -len(r["commits"]), -r["times"], r["job"]))
    for r in out:
        r["commits"] = len(r["commits"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", help="owner/name")
    ap.add_argument("--days", type=int, default=30, help="how far back to look (default 30)")
    ap.add_argument("--branch", help="only runs of this branch")
    ap.add_argument("--workflow", help="only this workflow file, for example ci.yml")
    ap.add_argument("--max-runs", type=int, default=500, help="newest runs to look at (default 500)")
    ap.add_argument("--max-logs", type=int, default=100, help="job logs to download at most (default 100)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("--api", default=os.environ.get("GITHUB_API_URL", "https://api.github.com"),
                    help="API address, for GitHub Enterprise")
    args = ap.parse_args(argv)
    if not re.match(r"^[\w.-]+/[\w.-]+$", args.repo):
        ap.error("write the repository as owner/name")
    api = Api(args.api, find_token())
    notes = []
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=args.days)).strftime("%Y-%m-%d")
    query = {"status": "completed", "created": ">=" + since}
    if args.branch:
        query["branch"] = args.branch
    where = "/workflows/%s" % urllib.parse.quote(args.workflow) if args.workflow else ""
    try:
        runs = api.pages("/repos/%s/actions%s/runs?%s" % (args.repo, where, urllib.parse.urlencode(query)),
                         "workflow_runs", args.max_runs)
        flakes, commits = collect(api, args.repo, runs, args.max_logs, notes.append)
    except urllib.error.HTTPError as exc:
        reason = {401: "the token is not valid", 403: "no access or too many requests, set GITHUB_TOKEN",
                  404: "no such repository or workflow, or it is private and the token cannot read it",
                  429: "too many requests"}.get(exc.code, exc.reason)
        print("GitHub answered HTTP %d: %s" % (exc.code, reason), file=sys.stderr)
        return 2
    except urllib.error.URLError as exc:
        print("Cannot reach %s: %s" % (args.api, exc.reason), file=sys.stderr)
        return 2
    rows = summarize(flakes)
    if args.json:
        print(json.dumps({"tool": "ci_flakes", "format": 1, "repo": args.repo, "since": since, "runs": len(runs),
                          "commits": commits, "flaky": rows, "notes": notes}, indent=1))
        return 1 if rows else 0
    print("%s: %d finished run%s since %s" % (args.repo, len(runs), "" if len(runs) == 1 else "s", since))
    if not api.token:
        print("No token, so test names cannot be read from the logs. Set GITHUB_TOKEN to see them.")
    if rows:
        print("\nFailed and then passed on the same commit:\n")
        head, body = ["TEST", "JOB", "COMMITS", "LAST"], [
            [r["test"] or "(step) %s" % (r["step"] or "?"), r["job"], str(r["commits"]), r["last"]] for r in rows]
        widths = [max(len(x[i]) for x in [head] + body) for i in range(4)]
        for x in [head] + body:
            print("  ".join(c.ljust(w) for c, w in zip(x, widths)).rstrip())
        print("\nNewest example: %s" % max(rows, key=lambda r: r["last"])["url"])
        print("Next: run flaky_run.py on these tests (skill find-flaky-tests).")
    else:
        print("No job failed and then passed on the same commit.")
    for n in notes[:5]:
        print("note: " + n)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
