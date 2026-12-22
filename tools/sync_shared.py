#!/usr/bin/env python3
"""Keep the shared scripts identical in every skill that ships them.

Each skill can be installed on its own, so each one needs its own copy of the
engine. Edit the files in skills/find-flaky-tests/scripts and run this script.

  python3 tools/sync_shared.py           copy
  python3 tools/sync_shared.py --check   exit code 1 if a copy differs
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = "find-flaky-tests"
ENGINE = ["flakylib.py", "flaky_probe.py", "flaky_probe.cjs", "flaky_probe.mjs"]
COPIES = {
    "flaky-test-root-cause": ENGINE + ["flaky_run.py"],
    "prove-flaky-fix": ENGINE + ["flaky_run.py"],
    "flaky-tests-in-ci": ENGINE + ["flaky_run.py"],
}


def read(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def main():
    check, bad = "--check" in sys.argv[1:], 0
    for skill, names in COPIES.items():
        for name in names:
            src = os.path.join(ROOT, "skills", SOURCE, "scripts", name)
            dst = os.path.join(ROOT, "skills", skill, "scripts", name)
            if read(src) == read(dst) and not os.path.islink(dst):
                continue
            bad += 1
            print("%s: %s" % ("differs" if check else "copied", os.path.relpath(dst, ROOT)))
            if not check:
                if os.path.lexists(dst):
                    os.remove(dst)
                shutil.copy(src, dst)
    if check:
        print("%d shared files differ" % bad)
    return 1 if check and bad else 0


if __name__ == "__main__":
    sys.exit(main())
