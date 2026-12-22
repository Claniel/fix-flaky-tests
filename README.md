# Fix flaky tests: Agent Skills for Claude Code, Codex, Cursor and Gemini CLI

**Five Agent Skills that find flaky tests, name the real cause by experiment, fix it, and prove with statistics that it is fixed. For pytest, Jest, Vitest, Playwright, JUnit, Go and Rust.**

[![CI](https://github.com/Claniel/fix-flaky-tests/actions/workflows/ci.yml/badge.svg)](https://github.com/Claniel/fix-flaky-tests/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Claniel/fix-flaky-tests)](https://github.com/Claniel/fix-flaky-tests/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-1b2340.svg)](LICENSE)

![why_flaky.py names the test that breaks another test, prove_fix.py proves the fix](docs/demo.svg)

*Real output, shortened, from the [pytest example](examples/pytest) in this repository.*

```bash
npx skills add Claniel/fix-flaky-tests
```

Then ask: *"This test fails sometimes in CI. Find out why and fix it."* Without a
skill an agent usually reads the code, guesses, adds a sleep or a retry, sees
one green run and says "fixed". With these skills it runs experiments, and it
has to show the numbers.

## The skills

| Skill | What it does | Try asking |
|-------|--------------|------------|
| [find-flaky-tests](skills/find-flaky-tests/SKILL.md) | Runs your test command many times while order, seeds, time zone, date, network and CPU speed change. Prints the failure rate of every test and how sure it is | "CI is red sometimes. Which tests are flaky?" |
| [flaky-test-root-cause](skills/flaky-test-root-cause/SKILL.md) | Pins everything, lets go of one thing at a time and names the cause. For order problems it finds the test that breaks the other one | "Why does this test fail only in the full suite?" |
| [fix-flaky-test](skills/fix-flaky-test/SKILL.md) | Before and after code for the usual causes in seven test tools. Checks the diff for sleeps, retries, skips and removed assertions | "Fix it without a sleep or a retry" |
| [prove-flaky-fix](skills/prove-flaky-fix/SKILL.md) | Says how many green runs you need, repeats the failing conditions on the fixed code and compares before and after | "Is it really fixed now?" |
| [flaky-tests-in-ci](skills/flaky-tests-in-ci/SKILL.md) | Lists tests that failed and then passed on the same commit in GitHub Actions, and adds a workflow that runs changed tests 30 times in pull requests | "Which tests do people always rerun here?" |

Each skill works alone, but they follow each other: find, explain, fix, prove.

## Install

**Any agent** with the [skills CLI](https://github.com/vercel-labs/skills) (Codex, Cursor, Gemini CLI, Antigravity CLI, Claude Code and many more):

```bash
npx skills add Claniel/fix-flaky-tests          # this project
npx skills add Claniel/fix-flaky-tests -g       # all your projects
```

**Claude Code** as a plugin:

```
/plugin marketplace add Claniel/fix-flaky-tests
/plugin install flaky-tests@fix-flaky-tests
```

<details>
<summary><b>Codex, Cursor, Gemini CLI, or by hand</b></summary>

```bash
npx skills add Claniel/fix-flaky-tests -a codex
npx skills add Claniel/fix-flaky-tests -a cursor
gemini skills install https://github.com/Claniel/fix-flaky-tests.git --path skills

git clone https://github.com/Claniel/fix-flaky-tests.git      # by hand
cp -r fix-flaky-tests/skills/* ~/.agents/skills/              # or .claude/skills, .cursor/skills ...
```
</details>

The scripts are plain Python 3.9 with no packages, so you can also use them
without an agent. Try it on the planted tests (about one minute):

```bash
git clone https://github.com/Claniel/fix-flaky-tests.git && pip install pytest
cd fix-flaky-tests/examples/pytest/flaky
python3 ../../../skills/flaky-test-root-cause/scripts/why_flaky.py --test 'test_order.py::test_default_discount' -- pytest
```

## How it works

### 1. Measure

```text
$ python3 flaky_run.py --runs 30 --vary all --save runs.json -- pytest
TEST                                               FAILED  RUNS  RATE  95% RANGE    VERDICT
test_labels.py::test_labels                        25      38    66%   49% to 80%   FLAKY
test_order.py::test_new_account_has_no_orders      23      38    61%   43% to 76%   FLAKY
test_random.py::test_total                         18      38    47%   31% to 64%   FLAKY
test_order.py::test_default_discount               16      38    42%   26% to 59%   FLAKY
test_dates.py::test_receipt_date                   15      38    39%   24% to 57%   FLAKY
test_shared.py::test_server_starts                 7       38    18%   7.7% to 34%  FLAKY
test_shared.py::test_export                        7       38    18%   7.7% to 34%  FLAKY
test_thumbnail.py::test_thumbnail_is_ready         7       38    18%   7.7% to 34%  FLAKY
test_rates.py::test_exchange_rate_service_answers  4       38    11%   2.9% to 25%  FLAKY
test_dates.py::test_renewal_is_next_year           2       38    5.3%  0.6% to 18%  FLAKY

11 tests never failed in 38 runs. A test that fails in 7.6% of the runs or more would have shown up with 95% certainty.
```

One green run says nothing about these tests. A test that fails in 10% of the
runs passes 10 times in a row in 35% of the cases. (30 runs give 38 results here,
because some runs start two copies at once to find shared ports and files.)

### 2. Name the cause by experiment

The script pins the order, the random seed, the hash seed, the time zone, the
date, the network and the speed of the machine. Then it changes one at a time.
If the failure rate changes with it, that is the cause.

```text
$ python3 why_flaky.py --test 'test_order.py::test_default_discount' -- pytest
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
  Look here
    test_order.py:11  assert shop.price(100) == 90
    test_order.py:6  shop.settings["discount"] = 50
    test_order.py:7  assert shop.price(100) == 50
  Make it fail on demand: python3 flaky_run.py --runs 10 --pin 'tz=UTC,random=1,hash=0,order=4' --save before.json -- pytest
  Fix: Reset the shared state after each test, or give every test its own copy.

1 flaky, 0 broken, 0 healthy
```

It can tell these apart: test order (with the guilty test), random data, order
of a set or map, time zone, calendar date, network, timing and races, shared
ports, files and databases, tests that run at the same time, and leftovers from
an earlier run.

### 3. Fix the cause

The references show the wrong and the right code side by side, for example for
[pytest](skills/fix-flaky-test/references/pytest.md),
[Jest and Vitest](skills/fix-flaky-test/references/javascript.md),
[Playwright](skills/fix-flaky-test/references/playwright.md),
[JUnit](skills/fix-flaky-test/references/junit5.md),
[Go](skills/fix-flaky-test/references/go.md) and
[Rust](skills/fix-flaky-test/references/rust.md). `check_fix.py` reads the diff and
reports a sleep, a retry, a skip, a longer timeout or a missing assertion.

### 4. Prove it

```text
$ python3 flaky_run.py --runs 10 --pin 'tz=UTC,random=1,hash=0,order=4' --save before.json -- pytest
TEST                                  FAILED  RUNS  RATE  95% RANGE    VERDICT
test_order.py::test_default_discount  10      10    100%  74% to 100%  EVERY RUN

# before the fix
$ python3 prove_fix.py run --before before.json --test 'test_order.py::test_default_discount' -- pytest
TEST                                  BEFORE  AFTER  LUCK  VERDICT
test_order.py::test_default_discount  10/10   3/3    100%  STILL FAILS
NOT PROVEN

# after the fix
$ python3 prove_fix.py run --before before.json --test 'test_order.py::test_default_discount' -- pytest
TEST                                  BEFORE  AFTER  LUCK      VERDICT
test_order.py::test_default_discount  10/10   0/3    1 in 286  PROVEN
PROVEN: 99% sure for every test above.
```

If a test failed 3 of 50 times, you need 179 green runs to be 99% sure. If you
first find the condition that makes it fail 10 of 10 times, 3 are enough. That is
why the cause comes before the proof. There is a
[calculator](https://claniel.github.io/fix-flaky-tests/#calculator) for your numbers.

## Keep new flaky tests out

[flaky-pr.yml](skills/flaky-tests-in-ci/assets/flaky-pr.yml) runs only the test
files that a pull request adds or changes, 30 times, under changing conditions.
[flaky-report.yml](skills/flaky-tests-in-ci/assets/flaky-report.yml) lists every
Monday which tests failed and then passed on the same commit. Both need only
read access and no secrets.

## What is tested

The folder [examples](examples) holds small projects with planted flaky tests,
healthy tests that only look suspicious, and the same tests fixed.
On every change CI runs the scripts on them with the real test tools:

| Test tool | Planted tests | Causes |
|-----------|---------------|--------|
| pytest 9.2 | 10 | order (2), random data, set order, time zone, date, network, timing, port, file |
| Jest 30.5 and Vitest 5.1 | 9 each | order (2), random data, time zone, date, network, timing, port, file |
| Go 1.27 | 9 | order (2), random data, map order, time zone, network, timing, port, file |
| JUnit 6.1 with Maven Surefire 3.7 | 9 | order (2), random data, set order, time zone, network, timing, port, file |
| Rust 1.100 (`cargo test`) | 5 | shared state in threads, map order, timing, port, file |
| Playwright 1.66 | 4 | tests that share one account (3), timing |

In every project the scripts must find each planted test, name its cause (and
the guilty test for order problems), leave the healthy tests alone, accept the
fixed version and refuse the unfixed one. The number of runs is chosen so that
CI misses a planted test by bad luck less than once in a million.

Also tested in CI: `ci_flakes.py` on the normal output of all these tools and on a
real workflow run that fails first and passes on the rerun, `stress_changed.py` on a real git repository, unit tests for
every script with Python 3.9 and 3.13, and the installation with Claude Code, the
skills CLI and Gemini CLI.

**Not tested, or not possible:**

* Windows and macOS are not tested. Without Linux the slow machine experiment
  uses busy loops without pinning a CPU, and the network can only be cut for
  Python and Node.
* The date experiment needs the `faketime` command, and it does not work for Go,
  because Go programs do not use the C library for the time.
* Playwright, Jest and Vitest have no hash seed. In Go, Rust and Java the order
  of maps and sets cannot be pinned, so the script finds that cause by ruling out
  the others. The report says so.
* Gradle and other tools work through JUnit XML files. That way is covered by
  unit tests, not by a real project.
* Leftovers of an earlier run are checked only by a unit test, not in the examples.
* A cause that needs two conditions at the same moment (for example a race that
  only happens in one time zone) can be missed.
* The examples are small. In a big project expect more noise and longer runs, and
  give the scripts one file or package, not everything.

## FAQ

### What is a flaky test?

A test that passes and fails on the same code. The usual reasons are a missing
wait, tests that run at the same time, a dependency on the test order, random
data, time zones and dates, and calls to other servers.

### How many times must a test pass before I can call it fixed?

A test that fails with probability `p` passes `n` times by luck with probability
`(1 - p)^n`. To be 99% sure you need 7 green runs after a failure rate of 50%, 44
after 10%, and 459 after 1%.

### How do I find which test breaks another test?

`why_flaky.py --test 'tests/test_a.py::test_x' -- pytest tests`. It compares about
20 random orders, picks the test that always ran before a failure and never
before a success, and confirms it by running only the two in both orders.

### Why does my test fail only in CI?

Most often because CI is slower (`--pin stress`), runs in UTC (`--pin tz=UTC`), or
runs with another number of workers. Repeat the conditions of CI on your machine
and the failure usually comes with them.

### Are retries a fix?

No. The reason can be a real bug that users meet too. If you use retries, print a
list of the tests that needed one.

### Does it change my project?

The scripts change nothing in your project. They start your test command with
other environment variables and options, and write to a temporary folder. The
agent writes the fix, and you review it.

## Contributing

A flaky test that the scripts explain wrongly is the most useful report. See
[CONTRIBUTING.md](CONTRIBUTING.md).

If it saved you time, a star helps others find it.

## License

[MIT](LICENSE)
