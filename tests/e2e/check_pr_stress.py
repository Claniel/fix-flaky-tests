#!/usr/bin/env python3
"""End to end check of the pull request workflow with real git and real pytest.

Builds a small repository, follows the three steps of the skill (copy the
scripts, commit, run them against the base branch), and opens three "pull
requests": one with a flaky test, one with a healthy test, one without tests.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "skills/flaky-tests-in-ci/scripts")
FLAKY = """import random


def test_fails_half_of_the_time():
    assert random.random() < 0.5


def test_fine():
    assert True
"""


def main():
    repo = tempfile.mkdtemp()

    def git(*args):
        subprocess.run(["git", "-C", repo, "-c", "user.name=test", "-c", "user.email=test@example.com", *args], check=True,
                       stdout=subprocess.DEVNULL)

    def write(name, text):
        path = os.path.join(repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def pull_request(branch, files):
        git("checkout", "-q", "-b", branch, "main")
        for name, text in files.items():
            write(name, text)
        git("add", ".")
        git("commit", "-q", "-m", branch)
        env = dict(os.environ, GITHUB_STEP_SUMMARY=os.path.join(repo, "..", os.path.basename(repo) + ".md"))
        got = subprocess.run([sys.executable, ".github/flaky/stress_changed.py", "--base", "main", "--runs", "30", "--",
                              "pytest", "-q"], cwd=repo, env=env, stdout=subprocess.PIPE, text=True)
        print("== %s: exit code %d\n%s" % (branch, got.returncode, got.stdout), flush=True)
        return got.returncode, got.stdout

    git("init", "-q", "-b", "main")
    for path in glob.glob(SCRIPTS + "/*.py") + glob.glob(SCRIPTS + "/flaky_probe.*"):
        os.makedirs(os.path.join(repo, ".github/flaky"), exist_ok=True)
        shutil.copy(path, os.path.join(repo, ".github/flaky"))
    write(".gitignore", "__pycache__/\n.pytest_cache/\n")
    write("tests/test_old.py", FLAKY.replace("test_fails", "test_old_fails"))      # old tests are not checked again
    git("add", ".")
    git("commit", "-q", "-m", "first")

    code, out = pull_request("flaky", {"tests/test_new.py": FLAKY})
    # The chance that a test with a rate of 50% passes 30 times is 1 in a billion.
    assert code == 1 and "tests/test_new.py::test_fails_half_of_the_time" in out and "test_old" not in out
    assert "test_fine" not in out.split("repeat it")[0].split("never failed")[0]
    code, out = pull_request("healthy", {"tests/test_new.py": "def test_ok():\n    assert True\n"})
    assert code == 0 and "1 test never failed" in out
    code, out = pull_request("docs", {"docs/readme.txt": "hello\n"})
    assert code == 0 and "nothing to stress" in out
    with open(repo + ".md", encoding="utf-8") as fh:
        summary = fh.read()
    assert summary.count("### Stress test of changed tests") == 2
    shutil.rmtree(repo)
    print("the pull request check works")


if __name__ == "__main__":
    main()
