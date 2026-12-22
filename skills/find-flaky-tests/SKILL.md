---
name: find-flaky-tests
description: Find flaky tests by measuring them. Runs any test command many times (pytest, Jest, Vitest, Playwright, Go, JUnit with Maven, cargo test, or anything that writes JUnit XML), changes order, random seed, hash seed, time zone, date, network and CPU speed between the runs, and prints which test failed how often and how sure that is. Use when tests pass locally but fail in CI, when a test fails sometimes, randomly or intermittently, when a rerun turns CI green, or before saying that a test suite is stable.
license: MIT
compatibility: Python 3.9+ (standard library only) and the test tools of the project. Slow machine and network tests work best on Linux.
metadata:
  tested-with: pytest 9.2, Jest 30.5, Vitest 5.1, Playwright 1.66, Go 1.27, JUnit 6.1 with Maven Surefire 3.7, Rust 1.100
---

# Find flaky tests

A flaky test passes and fails on the same code. One green run says almost
nothing about it: a test that fails in 10% of the runs still passes 10 times
in a row in 35% of the cases. So measure. Do not guess from the source, and do
not change any code before you have seen the failure.

## Step 1: run it many times

```bash
python3 scripts/flaky_run.py --runs 30 -- pytest tests
python3 scripts/flaky_run.py --runs 30 -- npx vitest run
python3 scripts/flaky_run.py --runs 30 -- go test ./...
```

Everything after `--` is the normal test command of the project. The script
adds what it needs (report format, order seed), so leave the project settings
alone. It switches off retries of Vitest, Playwright and Maven Surefire, and
counts a retried pytest or Jest test as a failure, because a retry hides
exactly what you are looking for.

The result is a table:

```text
TEST                                               FAILED  RUNS  RATE  95% RANGE    VERDICT
test_labels.py::test_labels                        25      38    66%   49% to 80%   FLAKY
test_order.py::test_default_discount               16      38    42%   26% to 59%   FLAKY
test_dates.py::test_renewal_is_next_year           2       38    5.3%  0.6% to 18%  FLAKY

11 tests never failed in 38 runs. A test that fails in 7.6% of the runs or more would have shown up with 95% certainty.
```

(This was `--runs 30`. Some runs start two copies at once, so there are 38 results.)

* `FLAKY` failed sometimes. `BROKEN` failed every time, which is a normal bug.
* `95% RANGE` is where the true failure rate is. With few runs it is wide.
  Report the range, not only the rate.
* The last line says what the healthy tests have proven. Never write "the
  other tests are stable". Write "no other test failed in 30 runs".

Below the table each failure comes with its message and a command that repeats
the exact conditions.

## Step 2: nothing failed? Make it harder

```bash
python3 scripts/flaky_run.py --runs 50 --vary all -- pytest tests
```

| `--vary` | What changes between runs | Finds |
|----------|---------------------------|-------|
| `order` | random test order | tests that depend on each other |
| `random` | seed for random numbers | unlucky test data |
| `hash` | `PYTHONHASHSEED` | code that relies on the order of a set (Python) |
| `tz` | time zones 26 hours apart | local time mixed with UTC |
| `clock` | leap day, end of month, new year, clock change | calendar bugs (needs the `faketime` command) |
| `offline` | no network, only this machine | tests that call the internet |
| `stress` | one CPU shared with busy loops | races, fixed waits, tight timeouts |
| `copies` | the command starts twice at once | fixed ports, shared files and databases |

The default is `order,random,hash,tz`. `all` takes everything. The tests stay
on one CPU while `stress` is on, so the rest of the machine is not slowed down.

If a test only fails in CI, copy the conditions of CI: the same number of
workers, the same command, `stress` for the slow machine, and `TZ=UTC`.

## Step 3: how many runs?

| The test fails in | Runs to see it at least once, 95% sure | 99% sure |
|-------------------|----------------------------------------|----------|
| 50% of the runs | 5 | 7 |
| 10% | 29 | 44 |
| 5% | 59 | 90 |
| 1% | 299 | 459 |

Start with 30. If the suite is slow, give the command only the suspicious file
and use `--max-minutes`. `--jobs 4` runs several copies at the same time, but
only use it when the tests share no port, file or database.

## Step 4: keep the evidence

```bash
python3 scripts/flaky_run.py --runs 30 --save before.json -- pytest tests
```

Save this file before you change any code. The skill `prove-flaky-fix` needs it
to show that the fix works. Do not commit it.

Then find out why it fails with the skill `flaky-test-root-cause`.

## Any other test tool

```bash
python3 scripts/flaky_run.py --junit 'build/test-results/**/*.xml' -- ./gradlew test --rerun
python3 scripts/flaky_run.py --junit '{out}/r.xml' -- npx mocha --reporter xunit --reporter-option 'output={out}/r.xml'
python3 scripts/flaky_run.py -- make test
```

`{out}` is a fresh folder for every run and `{seed}` is the number for the test
order, if the tool can use one. Without `--junit` the script only knows the
exit code of the whole command. More about each tool, its options and its
limits: [references/runners.md](references/runners.md).

## Rules

* Never call a test flaky or stable after one or two runs.
* Do not add retries to see fewer failures. That removes the measurement.
* A flaky test can be a real bug in the product. Do not assume that only the
  test is wrong.
* Tell the user the numbers: failures, runs, range and conditions.
