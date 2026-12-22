---
name: fix-flaky-test
description: Fix a flaky test at its real cause instead of hiding it. Before and after code for test order and leaked state, random data, set and map order, time zones and dates, races and missing awaits, fixed ports and shared files, network calls and parallel tests, in pytest, Jest, Vitest, Playwright, JUnit 5 and 6, Go and Rust. Includes a script that reads the diff and flags sleeps, retries, skips, longer timeouts and removed assertions. Use when asked to fix or stabilise a flaky, intermittent or randomly failing test, to remove a sleep or a retry from tests, to review such a fix, or to decide about quarantine.
license: MIT
compatibility: The script needs Python 3.9+ (standard library only) and git.
metadata:
  tested-with: pytest 9.2, Jest 30.5, Vitest 5.1, Playwright 1.66, Go 1.27, JUnit 6.1, Rust 1.100
---

# Fix a flaky test for real

## Before you change code

1. You have seen it fail, and you know how often (skill `find-flaky-tests`).
2. You know the cause from an experiment or a clear stack trace, not from a
   feeling (skill `flaky-test-root-cause`).
3. You saved the failing runs (`before.json`).

If one of these is missing, do it first. A fix for the wrong cause looks the
same as a good one until the test fails again next week.

Then ask one question: **is the test wrong or the product?** A race, a crash on
the 29th of February or a wrong total for some random order is a product bug
that the test found by luck. Fix the product and keep a test for exactly that
case.

## The fix for each cause

| Cause | Fix | Not a fix |
|-------|-----|-----------|
| Another test changes state | reset the state after each test, or give each test its own copy | a fixed test order |
| Needs another test to run first | do the setup in a fixture or `beforeEach` | an `@Order` annotation |
| Random data | test fixed values and the edges on purpose. For property tests print the seed | one lucky seed for everything |
| Order of a set or map | sort before comparing, or compare as a set | `PYTHONHASHSEED=0` in CI |
| Time zone | UTC in the code, or pass the zone in. Test two zones | `TZ=UTC` only in CI |
| Calendar date | pass the date in, test leap day and end of month as normal cases | "runs again tomorrow" |
| Timing | wait for the event: join, await, channel, poll with a deadline | a longer sleep |
| Fixed port or file | port 0, a temporary folder per test | running the suite in one worker |
| Shared database | a transaction that rolls back, or a schema per worker | a lock around all tests |
| Network | a local fake of the service, plus one separate check of the real one | retry on network errors |
| Tests at the same time share state | pass values in, one account per test | `--test-threads=1` |
| Leftovers | cleanup that also runs after a failure, unique names | deleting the files by hand |

Real before and after code, taken from projects that run in CI (a shared database
and leftovers are only described):

* [references/pytest.md](references/pytest.md)
* [references/javascript.md](references/javascript.md) for Jest and Vitest
* [references/playwright.md](references/playwright.md)
* [references/junit5.md](references/junit5.md) for JUnit 5 and 6
* [references/go.md](references/go.md)
* [references/rust.md](references/rust.md)

## Waiting, done right

Nearly every "add a sleep" can be replaced. Take the first one that fits:

1. **Wait for the thing itself.** `thread.join()`, `await promise`,
   `<-done`, `future.get(...)`.
2. **Let the code tell you.** Return a promise, close a channel, set an event.
3. **Poll with a deadline.** Check every 50 ms, give up after 30 s with a clear
   message. Playwright `expect(locator)`, Vitest `expect.poll`, Awaitility and
   Testing Library `waitFor` do this.
4. **Control the clock.** Fake timers for code that waits for time to pass.

A deadline is not a sleep. It ends as soon as the event happens and only
costs time when something is broken, so make it generous.

## Check your own diff

```bash
python3 scripts/check_fix.py                     # uncommitted changes
python3 scripts/check_fix.py --base origin/main  # the whole branch
```

It flags added sleeps, retries, skipped tests, longer timeouts, pinned order or
worker counts, and assertions that were removed. For each finding either
change the code or say in one sentence why it is right. If a line must stay,
end it with `flaky-ok: reason`.

## When is a retry, a skip or quarantine right?

* **Never** as the fix. A test that fails 10% of the time and is retried twice
  still hides a bug that hits 1 of 10 users.
* **Quarantine** is right when the test blocks other people now and the fix
  needs more time: move it out of the blocking job, keep running it, open an
  issue with an owner and a date. How to do it in each tool:
  [references/quarantine.md](references/quarantine.md).
* **Delete** the test when another test covers the same thing. Say so.

## After the fix

Prove it with the skill `prove-flaky-fix`, with the same conditions that made it
fail. Only then say "fixed". In the pull request write the cause, the change,
and the numbers before and after.
