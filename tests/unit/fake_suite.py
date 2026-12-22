"""A pretend test runner for the unit tests. No test framework needed.

  python fake_suite.py OUT.xml SEED STATE_FOLDER name...

Every name is a behaviour: ok, broken, hash, tz, order, port, boom, twice.
"""
import os
import random
import sys
import time

out, seed, state = sys.argv[1], int(sys.argv[2]), sys.argv[3]
names = sys.argv[4:]
if seed:
    random.Random(seed).shuffle(names)
rows, done = [], []
for name in names:
    bad = False
    if name == "broken":
        bad = True
    elif name == "hash":
        bad = "".join({"a", "b"}) != "ab"
    elif name == "tz":
        time.tzset()
        bad = time.localtime(0).tm_hour != 0
    elif name == "order":
        bad = "ok" in done
    elif name == "port":              # fails when another copy is running
        lock = os.path.join(state, "lock")
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            time.sleep(0.6)
            os.remove(lock)
        except FileExistsError:
            bad = True
    elif name == "twice":             # breaks after the first run
        marker = os.path.join(state, "marker")
        bad = os.path.exists(marker)
        open(marker, "w").close()
    elif name == "boom":
        sys.exit("boom before any result")
    elif name == "hang":
        time.sleep(60)
    done.append(name)
    rows.append('<testcase classname="fake" name="%s">%s</testcase>'
                % (name, '<failure message="%s is unhappy"/>' % name if bad else ""))
with open(out, "w") as fh:
    fh.write("<testsuite>%s</testsuite>" % "".join(rows))
sys.exit(1 if any("<failure" in r for r in rows) else 0)
