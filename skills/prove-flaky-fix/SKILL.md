---
name: prove-flaky-fix
description: Prove with simple statistics that a flaky test is really fixed. Calculates how many green runs are needed for a given failure rate, compares failures before and after with Fisher's exact test, and repeats the same conditions (order, seeds, time zone, slow machine, two copies) on the fixed code. Use after fixing a flaky or intermittent test, when someone asks "is it fixed now?" or "how many times do I have to run it?", and always before you tell the user that a flaky test is fixed.
license: MIT
compatibility: Python 3.9+ (standard library only) and the test tools of the project.
metadata:
  tested-with: pytest 9.2, Jest 30.5, Vitest 5.1, Playwright 1.66, Go 1.27, JUnit 6.1 with Maven Surefire 3.7, Rust 1.100
---

# Prove that a flaky test is fixed

"It passed three times" is not proof. A test that fails in 1 of 10 runs passes
three times in a row in 73% of the cases, fixed or not.

## The one formula

If a test fails with probability `p`, it passes `n` times in a row by pure
luck with probability `(1 - p)^n`. Turn it around and you get the number of
green runs you need:

| The test failed in | 10 green runs by luck | Runs for 95% sure | 99% sure | 99.9% sure |
|--------------------|-----------------------|-------------------|----------|------------|
| 50% of the runs | 0.1% | 5 | 7 | 10 |
| 30% | 2.8% | 9 | 13 | 20 |
| 20% | 11% | 14 | 21 | 31 |
| 10% | 35% | 29 | 44 | 66 |
| 5% | 60% | 59 | 90 | 135 |
| 2% | 82% | 149 | 228 | 342 |
| 1% | 90% | 299 | 459 | 688 |

`python3 scripts/prove_fix.py table` prints it.

There is a catch: you do not know `p`, you only measured it. If you saw 3
failures in 50 runs, the true rate can be anything from 1.3% to 17%. The script
takes that into account with Fisher's exact test, which asks: if nothing had
changed, how likely is it that all the failures land in the "before" group?

```text
$ python3 scripts/prove_fix.py need --before 3/50
Before: 3 of 50 failed (6%, the true rate is somewhere from 1.3% to 17%).
Needed: 179 green runs under the same conditions to be 99% sure.
  75 so that the old rate cannot hide by luck, 179 because the old rate is only an estimate (Fisher exact test).
Shorter way: make it fail more often first. After 10 failures in 10 runs, 3 green runs are enough.
```

## The fast way: make it fail on demand first

The more often the test fails before the fix, the fewer runs you need after it.
So first repeat the failure under the condition that causes it. The skill
`flaky-test-root-cause` prints the exact command.

```bash
# 1. before the fix: 10 of 10 fail
python3 scripts/flaky_run.py --runs 10 --pin 'order=4' --save before.json -- pytest tests

# 2. fix the cause

# 3. after the fix: same conditions, the script works out the number of runs
python3 scripts/prove_fix.py run --before before.json -- pytest tests
```

```text
TEST                                  BEFORE  AFTER  LUCK      VERDICT
test_order.py::test_default_discount  10/10   0/3    1 in 286  PROVEN

PROVEN: 99% sure for every test above.
```

| Verdict | Meaning | What to do |
|---------|---------|------------|
| `PROVEN` | enough green runs, and the difference is not luck | done, go to the last check |
| `TOO FEW RUNS` | all green, but it could still be luck | run more, or raise the failure rate before the fix |
| `STILL FAILS` | it failed again | the cause was wrong or there is a second one |
| `NOT RUN` | the test is skipped, renamed or deleted | that is not a fix |
| `NEW FAILURE` | another test fails now | the fix broke or uncovered something |

If you have only counts, for example from CI, compare them directly:

```bash
python3 scripts/prove_fix.py compare --before 7/60 --after 0/80
```

## Last check: the normal way

The proof above covers the condition that you found. Now run the whole
suite once with everything changing, to see that nothing else is wrong:

```bash
python3 scripts/flaky_run.py --runs 30 --vary all -- pytest tests
```

## Rules

* The same conditions before and after. Green runs on a fast, idle machine say
  nothing about a test that failed on a slow one.
* The runs must be real runs. Go needs `-count=1`, otherwise it shows cached
  results (the script adds it).
* No retries during the proof. A retried test that passes counts as a failure.
* Zero failures before the fix means there is nothing to compare with. Say that
  the failure was never reproduced and that the fix is a guess.
* One failure after the fix is enough to know that it is not fixed. Do not run
  again until it is green.
* Report the numbers, for example: "Failed 10 of 10 runs with order seed 4
  before the change and 0 of 20 after it." More about the statistics and good
  sentences for a pull request: [references/statistics.md](references/statistics.md).
