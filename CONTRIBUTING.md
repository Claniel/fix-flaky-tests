# Contributing

Fixes, new causes and new test tools are welcome.

## The one rule: show it with a test that really is flaky

Every claim in this repository is checked by running something. If you add a
cause or a test tool, add a planted flaky test for it:

1. `examples/<tool>/flaky/` holds the test with the problem.
2. `examples/<tool>/fixed/` holds the same test with the right fix.
3. `examples/<tool>/expected.json` says which cause the script must name.
4. Add healthy tests that look suspicious but are fine. They must stay out of
   the report.

A planted test that depends on luck must fail in at least half of the runs, so
that CI misses it less than once in a million (the numbers are explained in
`tests/e2e/check_example.py`).

## Layout

```
skills/<name>/SKILL.md      what the agent reads first (at most 250 lines)
skills/<name>/references/   details, opened when needed
skills/<name>/scripts/      Python 3.9+, standard library only
examples/                   flaky and fixed projects for each test tool
tests/unit/                 unit tests for every script
tests/e2e/                  checks with the real test tools
tools/                      lint and sync
```

Every skill can be installed alone, so the shared engine
(`flakylib.py`, `flaky_run.py`, `flaky_probe.*`) is copied into the skills that
need it. Change it only in `skills/find-flaky-tests/scripts/` and run
`python3 tools/sync_shared.py`. The code blocks in the references come from the
examples. Change the example and run `python3 tools/sync_snippets.py`.

## Before you open a pull request

```bash
python3 tools/lint_skills.py
python3 -m unittest discover -s tests/unit
python3 tests/e2e/check_example.py pytest      # or the example you changed
```

The last command runs the tests about 300 times and takes some minutes.

## Writing style

* Plain English, short sentences, concrete commands.
* No em dashes or en dashes (the linter checks this).
* Say what the tool cannot do. A wrong cause is worse than no cause.
* Scripts must never print tokens, and must not send anything anywhere except
  `ci_flakes.py`, which reads the GitHub API.
