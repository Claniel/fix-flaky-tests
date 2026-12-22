"""Make the scripts of every skill importable in the unit tests."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKILLS = os.path.join(ROOT, "skills")
FAKE = os.path.join(ROOT, "tests", "unit", "fake_suite.py")
for skill in ("find-flaky-tests", "flaky-test-root-cause", "fix-flaky-test", "prove-flaky-fix", "flaky-tests-in-ci"):
    path = os.path.join(SKILLS, skill, "scripts")
    if path not in sys.path:
        sys.path.append(path)
