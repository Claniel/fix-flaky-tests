#!/usr/bin/env python3
"""End to end check of ci_flakes.py with the real GitHub API.

Starts the workflow planted-flake.yml, waits until it fails, starts the failed
job again, waits until it passes, and then ci_flakes.py must name the test.
Needs GITHUB_TOKEN with write access to Actions. Runs only in CI.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "skills/flaky-tests-in-ci/scripts/ci_flakes.py")
REPO, REF = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REF_NAME"]
WANT = "tests/e2e/planted/test_rerun.py::test_passes_on_the_second_attempt"


def api(method, path, data=None):
    request = urllib.request.Request(
        "%s/repos/%s/actions%s" % (os.environ.get("GITHUB_API_URL", "https://api.github.com"), REPO, path), method=method,
        data=json.dumps(data).encode() if data else None,
        headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        body = answer.read()
    return json.loads(body) if body else {}


def wait_for(attempt, known):
    """Wait until the newest unknown run has finished this attempt."""
    deadline = time.time() + 600
    while time.time() < deadline:
        runs = [r for r in api("GET", "/workflows/planted-flake.yml/runs?per_page=20")["workflow_runs"] if r["id"] not in known]
        if runs and runs[0]["run_attempt"] == attempt and runs[0]["status"] == "completed":
            print("attempt %d: %s" % (attempt, runs[0]["conclusion"]), flush=True)
            return runs[0]
        time.sleep(5)
    sys.exit("the planted run did not finish in 10 minutes")


def main():
    known = {r["id"] for r in api("GET", "/workflows/planted-flake.yml/runs?per_page=100")["workflow_runs"]}
    api("POST", "/workflows/planted-flake.yml/dispatches", {"ref": REF})
    run = wait_for(1, known)
    assert run["conclusion"] == "failure", run["conclusion"]
    api("POST", "/runs/%d/rerun-failed-jobs" % run["id"])
    run = wait_for(2, known)
    assert run["conclusion"] == "success", run["conclusion"]
    for args in ([], ["--json"]):
        for _ in range(12):           # the list of runs needs some seconds to show the new result
            got = subprocess.run([sys.executable, SCRIPT, REPO, "--workflow", "planted-flake.yml", "--days", "1", *args],
                                 stdout=subprocess.PIPE, text=True)
            if got.returncode == 1:
                break
            time.sleep(10)
        print(got.stdout)
        assert got.returncode == 1, got.returncode
    names = [r["test"] for r in json.loads(got.stdout)["flaky"]]
    assert names == [WANT], names
    print("ci_flakes.py found the planted test and nothing else")


if __name__ == "__main__":
    main()
