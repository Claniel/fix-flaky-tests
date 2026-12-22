---
name: flaky-tests-in-ci
description: Find flaky tests in the history of GitHub Actions and stop new ones in pull requests. Lists the tests and jobs that failed and then passed on the same commit (a rerun turned them green), with how often and on how many commits, and adds a small workflow that runs new and changed tests 30 times before they are merged. Use when CI is red sometimes, when people press "Re-run failed jobs", when someone asks which tests are flaky in this repository, or wants to keep flaky tests out of the main branch.
license: MIT
compatibility: Python 3.9+ (standard library only). Reading logs needs a GitHub token or a logged in gh command line tool.
metadata:
  tested-with: GitHub Actions REST API, pytest 9.2, Jest 30.5, Vitest 5.1, Playwright 1.66, Go 1.27, JUnit 6.1 with Maven Surefire 3.7, Rust 1.100
---

# Flaky tests in GitHub Actions

If a job failed and then passed on the same commit, the code did not change.
Something in the test or in the machine did. That is the best list of flaky
tests you can get, and it already exists in the history of the repository.

## Part 1: read the history

```bash
python3 scripts/ci_flakes.py owner/repo
python3 scripts/ci_flakes.py owner/repo --days 60 --branch main --workflow ci.yml
```

```text
Claniel/fix-flaky-tests: 10 finished runs since 2026-12-21

Failed and then passed on the same commit:

TEST                                                                JOB                               COMMITS  LAST
tests/e2e/planted/test_rerun.py::test_passes_on_the_second_attempt  fails first, passes on the rerun  1        2026-12-22
```

* It compares the attempts of each run ("Re-run failed jobs") and separate runs
  of one workflow on the same commit. Pull request runs are only compared with
  their own attempts, because the merged base can change between two runs.
* Test names come from the job logs (pytest, unittest, Jest, Vitest, Playwright,
  Go, Maven, Gradle, cargo). GitHub deletes logs after 90 days by default, so old
  runs show only the step.
* `(step)` rows are often not tests at all: a download that failed, a runner
  that was lost. Say that to the user and do not look for a bug in the tests.
* More commits means more important. Start at the top.

**Token.** The script uses `GITHUB_TOKEN` or `GH_TOKEN`, or asks `gh auth token`.
It needs only read access to Actions. Never print the token or write it to a
file. Without a token it lists jobs and steps of public repositories.

The list misses flaky tests that nobody ran twice, and tests whose retries are
hidden in the test tool. So look at the test settings too: `retries` in
Playwright, `--reruns` in pytest, `rerunFailingTestsCount` in Maven.

Then take the first test and continue with the skill `find-flaky-tests`, using
the same command as the CI job.

## Part 2: stress new tests in pull requests

The cheapest moment to catch a flaky test is before it is merged. This runs only
the test files that a pull request adds or changes, many times, with changing
order, seeds, time zones, a slow machine and two copies at once.

1. Copy the scripts into the repository:

   ```bash
   mkdir -p .github/flaky && cp scripts/*.py scripts/flaky_probe.* .github/flaky/
   ```

2. Copy [assets/flaky-pr.yml](assets/flaky-pr.yml) to
   `.github/workflows/flaky-pr.yml` and change the two marked places: the setup
   steps and the test command.

3. Try it on this machine first:

   ```bash
   python3 .github/flaky/stress_changed.py --base origin/main -- pytest
   ```

What to expect:

* 30 runs find a test that fails in 10% of the runs or more with 95% certainty.
  For more use `--runs 59` (5%). A pull request without test changes takes
  a few seconds.
* The result is in the job summary, with a command to repeat each failure.
* Tests that need a database or other services need the same services in this
  job. Leave out `copies` with `--vary order,random,hash,tz,stress` if the whole
  suite shares one database on purpose.
* Ask the user before you make the check required.

## Part 3: a weekly list

[assets/flaky-report.yml](assets/flaky-report.yml) runs part 1 every Monday and
writes the table into the job summary. It uses the token of the workflow with
read access and needs no secret.

## Rules

* A rerun is fine to unblock people today. It is not a fix. Note the test.
* Do not switch on automatic retries to make CI green without telling the user
  what they hide.
* Do not download logs of other people's private repositories, and do not paste
  log lines that contain secrets, host names or mail addresses.
