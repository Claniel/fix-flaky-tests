# What the scripts do with each test tool

`flaky_run.py`, `why_flaky.py` and `prove_fix.py` share the same engine. It
recognises the tool from the command. For `npm test` and similar it looks into
`package.json`. Set it by hand with `--runner` if the guess is wrong.

| Tool | Results from | Random order | Random numbers pinned | Single test |
|------|--------------|--------------|-----------------------|-------------|
| pytest | own small plugin | modules, classes and functions | `random`, NumPy, Faker | yes |
| Jest | `--json` | tests inside a file (`--randomize`) | `Math.random` | yes |
| Vitest | JSON and own reporter | tests inside a file (`--sequence.shuffle.tests`) | `Math.random` | yes |
| Playwright | `--reporter=json` | no | no | yes |
| Go | `-json` | inside a package (`-shuffle`) | `math/rand` on or off | yes |
| Maven Surefire | XML reports | classes and methods | no | yes |
| cargo test | text output | no | no | yes |
| anything else | JUnit XML or exit code | if the command takes `{seed}` | no | no |

## pytest

The plugin is loaded through `PYTEST_ADDOPTS` and `PYTHONPATH`, so wrappers such
as `uv run pytest`, `poetry run pytest`, `tox` or `make` work if they pass the
environment on (tox: add both names to `pass_env`). It switches the order and
the seeds of pytest-randomly off, because two sources of random order would
spoil the experiment. With pytest-xdist (`-n 4`) the results of all workers are
collected.

Useful by hand:

```bash
pytest path/test_a.py::test_x path/test_a.py::test_y      # runs in this order
PYTHONHASHSEED=3 pytest path/test_a.py                    # one fixed order of sets
TZ=Asia/Kolkata pytest path/test_a.py
```

## Jest and Vitest

Every test file has its own module registry, so tests can only disturb each
other in memory inside one file. Between files they still share the disk,
ports and databases. The scripts add `run` to a bare `vitest`, so it never
waits in watch mode, and `--no-cache`, because the cache of Vitest starts files
that failed in the last run first. For Jest the setup files of the project are
kept.

`crypto.randomUUID()` and `crypto.getRandomValues()` cannot be pinned.

## Playwright

`--retries=0` is always set. By hand, `npx playwright test --repeat-each=20`
is the fastest way to see a rare failure, and `--fail-on-flaky-tests` turns a
test that passed only on a retry into an error. Playwright has no random
order, so use `--workers=1` against the normal run to find tests that disturb
each other.

## Go

`-count=1` is always set, otherwise Go shows cached results. Go cannot take a
random seed from outside, so the script only compares `GODEBUG=randautoseed=0`
(always the same numbers from `math/rand`) with the normal behaviour. Map
order, `math/rand/v2` and `crypto/rand` cannot be pinned. Also run
`go test -race ./...` and `go test -cpu 1,2,4 ./...`. The race detector names
the two lines that race, which is better than any statistic.

## Maven and Gradle

The order comes from `MethodOrderer.Random` and `ClassOrderer.Random` of JUnit
Jupiter with a fixed seed. Classes with their own `@TestMethodOrder` keep it.
Java starts nearly the same random numbers for the seeds 1, 2 and 3, so the
script turns `order=2` into a bigger number.
Compile once before you measure (`mvn test-compile`) and use `-o` to work
without downloads. When two copies run at once, the second one works in a
temporary copy of the project, because Maven writes its reports into `target`.

For Gradle use `--junit 'build/test-results/**/*.xml' -- ./gradlew test --rerun`.
The conditions zone, date, network, slow machine and two copies work, the order
does not change unless your build passes the JUnit settings on.

## cargo test

Tests run as threads of one process, so the most common problem is shared
state between tests that run at the same time. A shuffled order needs the
nightly tool chain (`-Z unstable-options --shuffle`). With
[cargo-nextest](https://nexte.st) every test has its own process, and
`--stress-count=100` repeats it.

## How the conditions are made

| Condition | How | Limits |
|-----------|-----|--------|
| `tz` | environment variable `TZ` | not on Windows |
| `clock` | `faketime` command (`apt install faketime`, `brew install libfaketime`) | not for Go, which does not use the C library |
| `offline` | Linux: a network namespace with loopback only. Elsewhere, and where Linux does not allow it (some CI machines): blocked connections in Python and Node, dead proxy settings for the rest | without the namespace, Go, Java and Rust programs that ignore proxy settings still reach the network |
| `stress` | Linux: the tests share one CPU with four busy loops (Maven two, Playwright one, because they start many processes that already compete). Elsewhere: that many busy loops for each CPU. `--vary` never combines it with `copies` | |
| `copies` | the command is started twice, each copy with its own random seed. With one seed both would choose the same "random" port or file name | both copies count as a run |

A failure under a condition is a fact about that condition. "Fails without a
network" does not prove that the network caused the failure in CI, but it proves
that the test needs the network.
