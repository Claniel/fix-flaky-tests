---
name: flaky-test-root-cause
description: Find out why a test is flaky with experiments instead of guesses. Pins order, random seed, hash seed, time zone, date, network, CPU speed and parallel runs, lets go of one at a time, and names the cause - test order (including the exact test that pollutes the state), random data, set or map order, time zone, leap days, network, race or missing await, fixed port or shared file, leftovers. Use when a test fails only sometimes, only in CI, only together with other tests, only when run alone, only at night, or when someone asks which test breaks another test. Works with pytest, Jest, Vitest, Playwright, Go, JUnit with Maven and cargo test.
license: MIT
compatibility: Python 3.9+ (standard library only) and the test tools of the project. Best on Linux.
metadata:
  tested-with: pytest 9.2, Jest 30.5, Vitest 5.1, Playwright 1.66, Go 1.27, JUnit 6.1 with Maven Surefire 3.7, Rust 1.100
---

# Why does this test fail only sometimes?

Reading the code gives you ideas. An experiment gives you the answer. Run the
experiment first, then read the lines it points to.

## Step 1: run the experiments

```bash
python3 scripts/why_flaky.py -- pytest tests                                  # all flaky tests of this command
python3 scripts/why_flaky.py --test 'tests/test_a.py::test_x' -- pytest tests # one test, much faster
python3 scripts/why_flaky.py -- npx vitest run
python3 scripts/why_flaky.py -- go test ./...
```

The script first pins everything (normal order, fixed seeds, UTC, normal
speed), then changes one thing at a time and compares with an exact test
(Fisher). About 100 runs of the command, so give it a small command: the file
or package of the flaky test, not the whole project. `--test` runs the test
alone where that is enough. `--only order,tz` limits the experiments.

## Step 2: read the answer

```text
test_order.py::test_default_discount
  CAUSE: test order: another test changes something that this test uses
  Error: assert 50 == 90
  Changed by: test_order.py::test_admin_can_raise_the_discount
  Evidence
    order shuffled   failed 8 of 20
    order fixed      failed 9 of 9
    this test alone  failed 0 of 10
    that test first  failed 3 of 3   only these tests
    that test after  failed 0 of 3   only these tests
    chance that this is luck: below 1 in a million
```

| Cause | What it means | Look for |
|-------|---------------|----------|
| test order, `Changed by` | another test leaves changed state behind | globals, module caches, environment variables, mocks that are not reset, rows in a database |
| test order, `Only works after` | the test needs something another test creates | missing setup, a test that logs in or creates the user |
| random data | some values break the test | is the value wrong in the test, or is it a real bug in the code? |
| order of a set or map | the test expects one fixed order | text built from a set, a Go map, a Rust `HashMap`, Java `Set.of` |
| time zone | local time and UTC are mixed | `new Date().getDate()`, `datetime.now()`, `time.Local`, `ZoneId.systemDefault()` |
| calendar date | fails on some days | "today plus one month", leap day, end of year |
| network | the test talks to another machine | real URLs, DNS, telemetry |
| timing | the test does not wait for something that still runs | fixed sleeps, a missing `await`, tight timeouts, a race |
| shared resource | two runs use the same port, file or database at once | fixed port numbers, `/tmp/name`, one test database |
| tests that run at the same time | threads or workers of one run share something | statics, environment variables, one test account |
| leftovers | the first run changes the disk or database, later runs fail | missing cleanup |
| random inside the process | nothing from outside changes it | see below |

## Step 3: check the answer before you fix

* Read the lines under `Look here`. They are hints from a text search, not proof.
* If it says `found by ruling out the rest`, the tool could not control the
  source of chance (Go map order, `Math.random` in a browser, `new Random()` in
  Java). Confirm it in the code.
* `Also depends on` means that there are two problems. Fix and prove them one
  after the other.
* A timing problem can be a race in the product. If the product code can give a
  wrong result to a user, fix it there, not in the test.
* Say to the user what was ruled out, for example "no failure in 20 random
  orders and 6 time zones".

Copy the command after `Make it fail on demand` and run it. It repeats the
failure in most or all runs and writes `before.json`. That makes the fix quick
to prove: a test that failed 10 of 10 times needs only 3 green runs, one that
failed 1 of 50 needs hundreds.

## Step 4: when the script finds nothing

1. More runs: `--runs 60`. With 20 runs a failure rate below 14% can be missed.
2. Take the exact command, worker count and versions from CI.
3. Read the failure message from CI and decide by the table in
   [references/decision-guide.md](references/decision-guide.md).
4. Use the race detector of the language: `go test -race`, `cargo miri` or
   ThreadSanitizer, `python -X dev` with `-W error`.
5. Tell the user: "not reproduced in N runs, so a rate above X% is ruled out".
   Do not invent a cause.

Then fix it with the skill `fix-flaky-test`.

## Rules

* No fix without a cause. No cause without an experiment or a clear stack trace.
* Do not run the scripts against a shared or production database. They start
  the tests about 100 times, sometimes twice at the same moment.
