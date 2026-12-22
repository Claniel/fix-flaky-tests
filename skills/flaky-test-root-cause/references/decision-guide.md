# Decision guide: from the symptom to the experiment

Use this when you cannot run the script, or to choose which experiment to run
first.

## By symptom

| You see | Likely cause | Quick check |
|---------|--------------|-------------|
| Passes alone, fails with the others | another test changes state | run the two suspects in both orders |
| Fails alone, passes with the others | another test does its setup | run it alone 5 times, it fails every time |
| Fails only with many workers | shared port, file, account or database row | one worker against many workers |
| Fails only in CI, always the same way | time zone, locale, missing file, other versions | run with `TZ=UTC` and the versions of CI |
| Fails only in CI, sometimes | slow machine, so timing | run with `--pin stress` |
| Failed around midnight or on the 29th, 30th or 31st | date or time zone | look at the timestamp of the failure in UTC and local time |
| `EADDRINUSE`, "address already in use" | fixed port, or a server from an earlier test is still open | search for the port number |
| "database is locked", "duplicate key", "already exists" | shared data or missing cleanup | two copies at once, then twice in a row |
| "element not found", "expected 1, got 0" in a UI test | the test did not wait | trace or screenshot at the moment of failure |
| Same items, other order in the message | set, map or query without `ORDER BY` | sort both sides |
| `ECONNRESET`, `ETIMEDOUT`, HTTP 429 or 503 | a real remote service | run with `--pin offline`: does it still pass? |
| Different test fails each time | something shared by all: memory, a server, the machine | watch memory, look at the first failure only |
| Numbers that differ in the last digits | float sums in another order, threads | compare with a tolerance |

## What each experiment proves

| Experiment | Fails | Never fails |
|------------|-------|-------------|
| The test alone, everything pinned | the cause is inside this test | it needs other tests or a changed condition to fail |
| Random order with a fixed seed, repeated | same seed, same result: order is the cause | order is ruled out up to the measured rate |
| Same random seed twice, two different results | the seed is not the cause | |
| `TZ` changed | local time is used somewhere | time zones are ruled out |
| One slow CPU | something has a race or a fixed wait | the test waits correctly |
| Two copies at the same moment | they meet at a port, file or database | the test is isolated |
| No network | the test needs another machine | network is ruled out |

"Never fails" always has a limit. After `n` clean runs a failure rate above
`1 - 0.05^(1/n)` is ruled out with 95% certainty: 26% after 10 runs, 14% after
20 runs, 5% after 59 runs.

## Find the polluting test by hand

If the test fails when the full list A, B, C, D runs before it:

1. Run the first half of the list and then the test, and the second half and
   then the test.
2. Keep the half that makes it fail and cut it again.
3. If neither half is enough, two tests are needed together. Keep one half
   complete while you cut the other one.

For 100 tests that is about 7 steps. The script is faster: it compares about 20
shuffled runs and looks for a test that always ran before a failure and never
before a success. With 20 random orders an innocent test fits that pattern by
luck in about 1 of a million cases. Then it confirms the answer with a run of
only the two tests in both orders.

```bash
pytest tests/test_a.py::test_polluter tests/test_b.py::test_victim
npx vitest run -t 'polluter|victim' --sequence.shuffle.tests --sequence.seed=7
npx jest -t 'polluter|victim' --randomize --seed=7
go test -run '^(TestPolluter|TestVictim)$' -shuffle=7 ./pkg
mvn test '-Dtest=CartTest#polluter+victim'
```

## How often do the causes occur?

Studies of fixed flaky tests in open source projects found the same top three
again and again: waiting for something asynchronous, concurrency, and test
order ([Luo et al., 2014](https://experts.illinois.edu/en/publications/an-empirical-analysis-of-flaky-tests/)).
Python is different: of 7,571 flaky tests in Python projects 59% depended on
the test order ([Gruber et al., 2021](https://arxiv.org/abs/2101.09077)). So
look at the experiment for your test, not at the average.
